"""Stimme: Pocket-TTS klein (german, int8, CPU), Entscheidung des Menschen 13.12.2026.

Pocket beginnt jeden Satz mit 0,27-0,47 s Stille (messungen.md); die wird abgeschnitten.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np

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
    def __init__(self, vorlage: Path):
        from pocket_tts import TTSModel
        self._modell = TTSModel.load_model(language="german", quantize=True)
        self._zustand = self._modell.get_state_for_audio_prompt(Path(vorlage), truncate=True)
        self.rate = int(self._modell.sample_rate)

    def sprich(self, text: str) -> Iterator[bytes]:
        """PCM s16le mono in Stuecken, so wie Pocket sie liefert (copy_state: Zustand bleibt heil)."""
        roh = (st.numpy() for st in self._modell.generate_audio_stream(self._zustand, text))
        for s in stille_vorn_kappen(roh, self.rate):
            yield pcm16(s)
