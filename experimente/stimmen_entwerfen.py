"""Grundstimmen fuer Pocket entwerfen (Issue #18): frau, kind, alt per OmniVoice-Stimmentwurf.

Kein Download: Das Modell liegt im HF-Cache des Containers jarvis-omnivoice (Docker-Volume
deploy_hf-cache), nicht in ~/.venvs/omnivoice (dort ist der Cache leer, gemessen 13.12.2026). Die
Jarvis-API kennt kein `instruct`, also laeuft das Skript im Container. GPU, vorher das Tor fragen
und reservieren. Aus WSL (13.12.2026 so gelaufen):

    docker exec jarvis-omnivoice mkdir -p /tmp/sv/experimente /tmp/sv/stimmen
    docker cp experimente/stimmen_entwerfen.py jarvis-omnivoice:/tmp/sv/experimente/
    docker cp stimmen/mann.wav jarvis-omnivoice:/tmp/sv/stimmen/
    docker exec -e HF_HUB_OFFLINE=1 -w /tmp/sv jarvis-omnivoice python experimente/stimmen_entwerfen.py
    docker cp jarvis-omnivoice:/tmp/sv/ausgabe/stimmen/entwurf/. ausgabe/stimmen/entwurf/
    docker exec jarvis-omnivoice rm -rf /tmp/sv

Je Stimme entstehen mehrere Versuche (Seeds) unter ausgabe/stimmen/entwurf/ (gitignored), dazu die
mittlere Tonhoehe (F0) je Versuch. Der Mensch oder der Agent waehlt einen und kopiert ihn nach
stimmen/<name>.wav. `mann` bleibt die Thorsten-Vorlage (Piper, CC0).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
import torch

REPO = Path(__file__).resolve().parent.parent
AUS = REPO / "ausgabe" / "stimmen" / "entwurf"
TEXT = ("Hallo, schön dich zu sehen! Heute ist ein wunderbarer Tag für ein kleines Abenteuer. "
        "Komm, wir gehen zusammen los und schauen, was wir finden.")
STIMMEN = {
    "frau": "female, young adult, moderate pitch",
    "kind": "male, child, high pitch",
    "alt": "male, elderly, low pitch",
}


def tonhoehe(wav: np.ndarray, rate: int) -> float:
    import librosa
    f0, stimmhaft, _ = librosa.pyin(wav.astype(np.float32), fmin=60, fmax=500, sr=rate)
    f0 = f0[stimmhaft & ~np.isnan(f0)]
    return float(np.median(f0)) if f0.size else float("nan")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur", nargs="*", default=list(STIMMEN))
    ap.add_argument("--versuche", type=int, default=3)
    args = ap.parse_args()
    from omnivoice import OmniVoice
    modell = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cuda:0", dtype=torch.float16)
    rate = int(getattr(modell, "sampling_rate", 24000))
    AUS.mkdir(parents=True, exist_ok=True)
    ergebnis = {}
    for name in args.nur:
        for seed in range(args.versuche):
            torch.manual_seed(seed)
            audio = modell.generate(text=TEXT, instruct=STIMMEN[name])
            wav = np.asarray(audio[0] if isinstance(audio, (list, tuple)) else audio, dtype=np.float32).reshape(-1)
            pfad = AUS / f"{name}_{seed}.wav"
            sf.write(pfad, wav, rate)
            f0 = tonhoehe(wav, rate)
            ergebnis[pfad.name] = {"instruct": STIMMEN[name], "dauer_s": round(len(wav) / rate, 2), "f0_hz": round(f0)}
            print(pfad.name, ergebnis[pfad.name], flush=True)
    vorlage = REPO / "stimmen" / "mann.wav"
    if vorlage.exists():
        w, r = sf.read(vorlage)
        ergebnis["mann.wav"] = {"dauer_s": round(len(w) / r, 2), "f0_hz": round(tonhoehe(np.asarray(w), r))}
        print("mann.wav", ergebnis["mann.wav"])
    (AUS / "ergebnis.json").write_text(json.dumps(ergebnis, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
