"""Stimmvorlagen als Dateien (Issue #33): Grundstimmen aus dem Repo, eigene aus der Web-Oberflaeche.

Eine Stimme ist eine WAV-Datei <name>.wav. Die Grundstimmen in stimmen/ sind versioniert und
nur lesbar; eigene liegen in eigene-stimmen/ (gitignored, private Proben kommen nie ins Repo, #19).
Was eine gute Probe ausmacht: docs/05-stimmen.md § „Sprachproben".
"""
from __future__ import annotations

import io
import re
import wave
from collections.abc import Callable
from pathlib import Path

NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
MIN_S, MAX_S = 2.0, 30.0       # Pocket nimmt hoechstens 30 s; empfohlen sind 5-15 s
MAX_BYTES = 8 * 1024 * 1024    # 30 s bei 48 kHz stereo sind 5,8 MB


class StimmFehler(ValueError):
    pass


def wav_dauer(daten: bytes) -> float:
    """Dauer in Sekunden einer WAV mit 16 bit, wie Pocket sie ohne soundfile liest."""
    try:
        with wave.open(io.BytesIO(daten), "rb") as w:
            if w.getsampwidth() != 2:
                raise StimmFehler(f"WAV mit {8 * w.getsampwidth()} bit, gebraucht werden 16 bit")
            if w.getnchannels() not in (1, 2):
                raise StimmFehler(f"WAV mit {w.getnchannels()} Kanaelen, erlaubt sind mono oder stereo")
            if not 8000 <= w.getframerate() <= 48000:
                raise StimmFehler(f"Abtastrate {w.getframerate()} Hz, erlaubt sind 8-48 kHz")
            return w.getnframes() / w.getframerate()
    except (wave.Error, EOFError) as e:
        raise StimmFehler(f"keine lesbare WAV-Datei ({e})") from None


class Stimmablage:
    def __init__(self, grund: Path, eigene: Path):
        self.grund = Path(grund)
        self.eigene = Path(eigene)

    def liste(self) -> list[dict]:
        """[{"name", "herkunft": "grund"|"eigen", "sekunden"}], Grundstimmen zuerst."""
        stimmen = []
        for herkunft, ordner in (("grund", self.grund), ("eigen", self.eigene)):
            for pfad in sorted(ordner.glob("*.wav")) if ordner.is_dir() else []:
                if not NAME.fullmatch(pfad.stem) or any(s["name"] == pfad.stem for s in stimmen):
                    continue  # eine Grundstimme laesst sich nicht ueberschreiben
                try:
                    sekunden = round(wav_dauer(pfad.read_bytes()), 1)
                except StimmFehler:
                    sekunden = None
                stimmen.append({"name": pfad.stem, "herkunft": herkunft, "sekunden": sekunden})
        return stimmen

    def namen(self) -> set[str]:
        return {s["name"] for s in self.liste()}

    def pfad(self, name: str) -> Path:
        for ordner in (self.grund, self.eigene):
            p = ordner / f"{name}.wav"
            if NAME.fullmatch(name) and p.is_file():
                return p
        raise FileNotFoundError(f"Stimme {name!r} gibt es nicht")

    def speichere(self, name: str, daten: bytes, laden: Callable[[Path], None] | None = None) -> dict:
        """Eine eigene Stimme ablegen oder ersetzen. Prueft Name, Format und Laenge. laden bekommt
        die Datei, bevor sie die alte ersetzt (Pocket liest sie ein); scheitert es, bleibt die alte."""
        if not NAME.fullmatch(name or ""):
            raise StimmFehler("Name: Kleinbuchstaben, Ziffern, - und _, hoechstens 32 Zeichen")
        if (self.grund / f"{name}.wav").exists():
            raise StimmFehler(f"{name!r} ist eine Grundstimme; bitte einen anderen Namen")
        if len(daten) > MAX_BYTES:
            raise StimmFehler(f"Datei zu gross ({len(daten) // 1024} KB, hoechstens {MAX_BYTES // 1024} KB)")
        sekunden = wav_dauer(daten)
        if not MIN_S <= sekunden <= MAX_S:
            raise StimmFehler(f"Probe ist {sekunden:.1f} s lang, erlaubt sind {MIN_S:.0f}-{MAX_S:.0f} s "
                              "(am besten 5-15 s)")
        self.eigene.mkdir(parents=True, exist_ok=True)
        tmp = self.eigene / f".{name}.neu.wav"  # Endung .wav, sonst braucht Pocket soundfile
        tmp.write_bytes(daten)
        try:
            if laden is not None:
                laden(tmp)
        except Exception as e:
            tmp.unlink(missing_ok=True)
            raise StimmFehler(f"Die Stimme laesst sich aus dieser Probe nicht bauen: {e}") from e
        tmp.replace(self.eigene / f"{name}.wav")
        return {"name": name, "herkunft": "eigen", "sekunden": round(sekunden, 1)}

    def loesche(self, name: str):
        if (self.grund / f"{name}.wav").exists():
            raise StimmFehler(f"{name!r} ist eine Grundstimme und bleibt")
        p = self.eigene / f"{name}.wav"
        if not NAME.fullmatch(name or "") or not p.is_file():
            raise FileNotFoundError(f"Eigene Stimme {name!r} gibt es nicht")
        p.unlink()


def als_wav(pcm: bytes, rate: int) -> bytes:
    """PCM s16le mono in eine WAV-Datei packen (Probe im Browser)."""
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return puffer.getvalue()
