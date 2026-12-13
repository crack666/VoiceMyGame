"""Pocket mit den Stimmentwuerfen pruefen (Issue #18): Tonhoehe und Verstaendlichkeit.

Je Vorlage in ausgabe/stimmen/entwurf/ (dazu stimmen/mann.wav) spricht Pocket zwei Saetze aus dem
Spiel, ueber denselben Weg wie der Dienst (vorleser.stimme.PocketStimme). Gemessen werden die
mittlere Tonhoehe (Autokorrelation) und die Wortfehlerrate per Whisper (CPU). Ausgabe:
ausgabe/stimmen/probe_<vorlage>.wav und ausgabe/stimmen/grundstimmen.json.

Zwei Schritte in zwei venvs (Pocket und Whisper liegen getrennt):
    ~/.venvs/spiel-vorleser-tts/bin/python experimente/grundstimmen_pruefen.py rendern
    ~/.venvs/jarvis/bin/python experimente/grundstimmen_pruefen.py hoeren
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "experimente"))

ENTWURF = REPO / "ausgabe" / "stimmen" / "entwurf"
AUS = REPO / "ausgabe" / "stimmen"
SAETZE = ["Ich habe gehört, dass Yamchu hier in der Gegend lebt.",
          "Hier muss es doch irgendwas geben, das ich essen kann."]


def tonhoehe(wav: np.ndarray, rate: int) -> float:
    """Median der Grundfrequenz stimmhafter 40-ms-Fenster (Autokorrelation, 70-500 Hz)."""
    n = int(0.04 * rate)
    lo, hi = int(rate / 500), int(rate / 70)
    schwelle = 0.1 * np.abs(wav).max()
    werte = []
    for i in range(0, len(wav) - n, n // 2):
        f = wav[i:i + n] - wav[i:i + n].mean()
        if np.abs(f).max() < schwelle:
            continue
        ak = np.correlate(f, f, "full")[n - 1:]
        if ak[0] <= 0:
            continue
        k = lo + int(np.argmax(ak[lo:hi]))
        if ak[k] / ak[0] > 0.5:
            werte.append(rate / k)
    return float(np.median(werte)) if werte else float("nan")


def rendern():
    from vorleser.stimme import PocketStimme
    shutil.copy(REPO / "stimmen" / "mann.wav", ENTWURF / "mann.wav")
    t0 = time.perf_counter()
    stimme = PocketStimme(ENTWURF, standard="mann")
    print(f"Pocket mit {len(stimme.namen)} Vorlagen geladen in {time.perf_counter() - t0:.1f} s", flush=True)
    for name in stimme.namen:
        t0 = time.perf_counter()
        pcm = np.frombuffer(b"".join(b"".join(stimme.sprich(s, name)) for s in SAETZE), dtype="<i2")
        pcm = pcm.astype(np.float32) / 32767
        sf.write(AUS / f"probe_{name}.wav", pcm, stimme.rate)
        print(f"{name:8s} {len(pcm) / stimme.rate:.1f} s Ton in {time.perf_counter() - t0:.1f} s", flush=True)


def hoeren():
    from faster_whisper import WhisperModel
    from stimmen_pruefen import wer, woerter
    whisper = WhisperModel("mobiuslabsgmbh/faster-whisper-large-v3-turbo", device="cpu",
                           compute_type="int8", cpu_threads=4)
    soll = woerter(" ".join(SAETZE))
    bericht = {}
    for pfad in sorted(AUS.glob("probe_*.wav")):
        name = pfad.stem.removeprefix("probe_")
        pcm, rate = sf.read(pfad, dtype="float32")
        segmente, _ = whisper.transcribe(str(pfad), language="de", beam_size=5)
        text = " ".join(s.text.strip() for s in segmente)
        bericht[name] = {"f0_hz": round(tonhoehe(pcm, rate)), "wer": round(wer(soll, woerter(text)), 3),
                         "text": text}
        print(f"{name:8s} F0 {bericht[name]['f0_hz']:4d} Hz  WER {bericht[name]['wer']:.3f}  {text}", flush=True)
    (AUS / "grundstimmen.json").write_text(json.dumps(bericht, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    {"rendern": rendern, "hoeren": hoeren}[sys.argv[1]]()
