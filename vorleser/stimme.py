"""Stimme: Pocket-TTS klein (german, int8, CPU), Entscheidung des Menschen 13.12.2026.
Engines im Vergleich und was eine neue liefern muss: docs/05-stimmen.md.

Pocket beginnt jeden Satz mit 0,27-0,47 s Stille (messungen.md); die wird abgeschnitten.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from .sprechtext import sprechtext

log = logging.getLogger(__name__)

STILLE_SCHWELLE = 0.02
VORLAUF_S = 0.03  # so viel bleibt vor dem ersten lauten Sample stehen


def stille_vorn_kappen(stuecke: Iterator[np.ndarray], rate: int) -> Iterator[np.ndarray]:
    """Reicht float32-Stuecke weiter, aber erst ab kurz vor dem ersten Sample ueber der Schwelle."""
    vorlauf = int(VORLAUF_S * rate)
    gestartet = False
    puffer = np.zeros(0, dtype=np.float32)
    for s in stuecke:
        s = np.asarray(s, dtype=np.float32).reshape(-1)
        if gestartet:
            yield s
            continue
        puffer = np.concatenate([puffer, s])
        laut = np.flatnonzero(np.abs(puffer) > STILLE_SCHWELLE)
        if laut.size:
            gestartet = True
            yield puffer[max(0, int(laut[0]) - vorlauf):]
        else:
            puffer = puffer[-vorlauf:]


def pcm16(s: np.ndarray) -> bytes:
    return (np.clip(s, -1.0, 1.0) * 32767).astype("<i2").tobytes()


class PocketStimme:
    """Pocket mit mehreren Stimmen: jede Datei stimmen/<name>.wav ist eine Vorlage (Issue #18).
    Alle Vorlagen werden beim Start eingelesen, damit die erste Ansage einer Figur nicht wartet."""

    def __init__(self, ordner: Path, standard: str = "mann", eigene: Path | None = None):
        from pocket_tts import TTSModel
        self._modell = TTSModel.load_model(language="german", quantize=True)
        self.rate = int(self._modell.sample_rate)
        self.standard = standard
        self._zustaende = {}
        for vorlage in sorted(Path(ordner).glob("*.wav")):
            self._zustaende[vorlage.stem] = self._zustand(vorlage)
        if standard not in self._zustaende:
            raise FileNotFoundError(f"Standardstimme {standard}.wav fehlt in {ordner}")
        # Eigene Stimmen aus der Web-Oberflaeche (#33). Eine kaputte Probe darf den Dienst nicht aufhalten.
        for vorlage in sorted(Path(eigene).glob("*.wav")) if eigene and Path(eigene).is_dir() else []:
            if vorlage.stem.startswith("."):
                continue  # halb hochgeladen
            if vorlage.stem in self._zustaende:
                log.warning("Eigene Stimme %s heisst wie eine Grundstimme, bleibt aussen vor", vorlage.name)
                continue
            try:
                self._zustaende[vorlage.stem] = self._zustand(vorlage)
            except Exception:  # noqa: BLE001
                log.exception("Eigene Stimme %s laedt nicht", vorlage.name)
        self._unbekannt_gemeldet: set[str] = set()
        self._lock = threading.Lock()
        log.info("Stimmen: %s", ", ".join(self._zustaende))

    def _zustand(self, vorlage: Path):
        return self._modell.get_state_for_audio_prompt(Path(vorlage), truncate=True)

    @property
    def namen(self) -> list[str]:
        return list(self._zustaende)

    def lade(self, name: str, vorlage: Path):
        """Eine Stimme neu einlesen oder ersetzen, ohne Neustart (#33). Dauert je Probe 1-8 s."""
        zustand = self._zustand(vorlage)
        self._zustaende[name] = zustand
        self._unbekannt_gemeldet.discard(name)

    def entferne(self, name: str):
        if name == self.standard:
            raise ValueError(f"{name!r} ist die Standardstimme des Dienstes")
        self._zustaende.pop(name, None)

    @staticmethod
    def sprechtext(text: str) -> str:
        """So geht der Text wirklich ans Modell, fuer das Protokoll (#42)."""
        return sprechtext(text)

    def sprich(self, text: str, stimme: str | None = None) -> Iterator[bytes]:
        """PCM s16le mono in Stuecken, so wie Pocket sie liefert (copy_state: Zustand bleibt heil).
        Eine unbekannte Stimme faellt auf die Standardstimme zurueck (einmal im Log gemeldet)."""
        if stimme is not None and stimme not in self._zustaende and stimme not in self._unbekannt_gemeldet:
            self._unbekannt_gemeldet.add(stimme)
            log.warning("Stimme %r gibt es nicht, nehme %r", stimme, self.standard)
        zustand = self._zustaende.get(stimme or self.standard, self._zustaende[self.standard])
        # Pocket rechnet in einem eigenen Faden und hoerte sonst nach einem Abbruch nicht auf, neben der
        # naechsten Ansage im selben Modell ("NOT thread-safe", pocket-tts 4.0.1).
        halt = threading.Event()
        roh = (st.numpy() for st in self._modell.generate_audio_stream(zustand, self.sprechtext(text), stop=halt))
        try:
            for s in stille_vorn_kappen(roh, self.rate):
                yield pcm16(s)
        finally:
            halt.set()
