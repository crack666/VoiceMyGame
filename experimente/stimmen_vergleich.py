"""Hoerprobe und Zeit bis zum ersten Ton je Stimme (Issue #4). Spike der Spec-Phase.

CPU: Piper (Thorsten high), Kokoro-Deutsch (Thorsten-Voice/Kokoro), Pocket-TTS (german_24l;
pocket_klein_int8 = german mit int8, wie Jarvis #54 gemessen).
GPU per HTTP, falls erreichbar: OmniVoice (Jarvis, :8181) und Fish Speech (ai-stack, :8180).

Laeuft in WSL mit der venv aus experimente/stimmen_umgebung.sh:
    ~/.venvs/spiel-vorleser-tts/bin/python experimente/stimmen_vergleich.py [--nur piper kokoro]

Pocket, OmniVoice und Fish klonen eine Stimme. Als Vorlage dient ein mit Piper gerenderter
Thorsten-Satz (Thorsten-Voice ist CC0), damit alle fuenf nach demselben Sprecher klingen.
Mit --protokoll kommen die Saetze aus dem Protokoll der Ansagen (#42) statt aus SAETZE, etwa alles
mit drei Punkten vom 20.12.:
    ... experimente/stimmen_vergleich.py --protokoll 2026-12-20 --suche '\\.\\.\\.' --anzahl 10

Ausgabe nach ausgabe/stimmen/ (gitignored): hoerprobe_<stimme>.wav mit allen Saetzen
hintereinander, dazu ergebnis_<stempel>.json mit den Zeiten.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
AUS = REPO / "ausgabe" / "stimmen"
PIPER_STIMME = Path.home() / ".cache" / "piper-voices" / "de_DE-thorsten-high.onnx"

# Die Dialogtexte aus testdaten/faelle.yaml, mit Umlauten
SAETZE = {
    "oolong": "Aber ein unglaublich starker Wind hat mich umgehauen, und als ich wieder zu mir kam, war ich hier.",
    "kampfkuenstler": "Bist du auch ein Kampfkünstler oder so? Ich höre manchmal, wie sich Leute über irgendein Training unterhalten.",
    "alter_mann": "Ja, ich hab gehört, was hinter der Östlichen Schlucht passiert ist. Ein schweres Erdbeben hat eine ganze Stadt ausgelöscht, oder?",
    "briefs": "Ich dachte, ich hätte von allem auf der Liste die richtige Menge, aber offenbar habe ich mehr geholt, als ich brauche. Haha.",
}
VORLAGE_TEXT = ("Guten Tag. Heute erzähle ich euch eine kleine Geschichte "
                "über einen mutigen Jungen und seine Freunde.")


def mono(a):
    a = np.asarray(a, dtype=np.float32)
    return a.mean(axis=1) if a.ndim > 1 else a


def espeak_bereitstellen():
    """misaki (Kokoro) braucht espeak-ng; ohne Systempaket aus espeakng-loader."""
    try:
        import espeakng_loader
        from phonemizer.backend.espeak.wrapper import EspeakWrapper
        os.environ.setdefault("PHONEMIZER_ESPEAK_LIBRARY", espeakng_loader.get_library_path())
        os.environ.setdefault("ESPEAK_DATA_PATH", espeakng_loader.get_data_path())
        EspeakWrapper.set_library(espeakng_loader.get_library_path())
        if hasattr(EspeakWrapper, "set_data_path"):
            EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
    except Exception as e:  # noqa: BLE001 - nur Hinweis, Kokoro meldet sich selbst
        print(f"  espeak-Hinweis: {e}")


def saetze_aus_protokoll(tag: str, suche: str, profil: str | None, anzahl: int) -> dict[str, str]:
    """Verschiedene Texte eines Tages, die zum regulaeren Ausdruck passen, die letzten zuerst."""
    from vorleser.protokoll import lies_tag
    saetze: dict[str, str] = {}
    for e in reversed(lies_tag(REPO / "protokoll", tag)):
        if (not profil or e["profil"] == profil) and re.search(suche, e["text"]) and e["text"] not in saetze.values():
            saetze[e["id"]] = e["text"]
    return dict(list(saetze.items())[:anzahl])


# --- Stimmen: jede liefert (sample_rate, erzeuge(text) -> Iterator[np.ndarray]) ---

def lade_piper():
    from piper import PiperVoice
    stimme = PiperVoice.load(str(PIPER_STIMME))

    def erzeuge(text):
        for stueck in stimme.synthesize(text):
            arr = getattr(stueck, "audio_float_array", None)
            if arr is None:
                arr = stueck.audio_int16_array.astype(np.float32) / 32768.0
            yield arr
    return stimme.config.sample_rate, erzeuge


def lade_kokoro():
    espeak_bereitstellen()
    import torch
    from huggingface_hub import hf_hub_download
    from kokoro import KModel, KPipeline
    repo = "Thorsten-Voice/Kokoro"
    cfg = hf_hub_download(repo, "config.json")
    gew = hf_hub_download(repo, "model.pth")
    vp = hf_hub_download(repo, "voices/thorsten.pt")
    modell = KModel(repo_id="hexgrad/Kokoro-82M", config=cfg, model=gew).to("cpu").eval()
    pipe = KPipeline(lang_code="d", repo_id="hexgrad/Kokoro-82M", model=modell)
    g2p = pipe.g2p
    # README-Workaround: kurzes ue 'ʏ' kennt Kokoros Vokabular nicht, nur 'y'
    pipe.g2p = lambda text: (lambda ps, tok: (ps.replace("ʏ", "y"), tok))(*g2p(text))
    stimme = torch.load(vp, map_location="cpu", weights_only=True)

    def erzeuge(text):
        for res in pipe(text, voice=stimme, speed=1.0):
            audio = res[2] if isinstance(res, tuple) else res.audio
            if hasattr(audio, "detach"):
                audio = audio.detach().cpu().numpy()
            yield audio
    return 24000, erzeuge


def lade_pocket(vorlage: Path, sprache="german_24l", int8=False):
    from pocket_tts import TTSModel
    modell = TTSModel.load_model(language=sprache, quantize=int8)
    zustand = modell.get_state_for_audio_prompt(vorlage, truncate=True)

    def erzeuge(text):
        for stueck in modell.generate_audio_stream(zustand, text):
            yield stueck.numpy()
    return modell.sample_rate, erzeuge


def lade_http(url: str, nutzlast):
    """GPU-Stimmen ohne Streaming: erster Ton = fertige Antwort."""
    stand = {"sr": None}

    def erzeuge(text):
        anfrage = urllib.request.Request(
            url, data=json.dumps(nutzlast(text)).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "Accept": "audio/wav"})
        with urllib.request.urlopen(anfrage, timeout=180) as antwort:
            audio, sr = sf.read(io.BytesIO(antwort.read()), dtype="float32")
        stand["sr"] = sr
        yield audio
    return stand, erzeuge


# --- Messung ---

def miss(erzeuge, text):
    stuecke, erster = [], None
    t0 = time.perf_counter()
    for s in erzeuge(text):
        if erster is None:
            erster = time.perf_counter() - t0
        stuecke.append(mono(s))
    return np.concatenate(stuecke), erster, time.perf_counter() - t0


def hoerprobe(name, sr, stuecke):
    pause = np.zeros(int(0.7 * sr), dtype=np.float32)
    alles = np.concatenate([x for s in stuecke for x in (s, pause)])
    spitze = float(np.abs(alles).max()) or 1.0
    pfad = AUS / f"hoerprobe_{name}.wav"
    sf.write(pfad, alles / spitze * 0.9, sr)
    return pfad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur", nargs="*", default=["piper", "kokoro", "pocket", "omnivoice", "fish"])
    ap.add_argument("--protokoll", metavar="TAG", help="Saetze aus dem Protokoll dieses Tages, JJJJ-MM-TT")
    ap.add_argument("--suche", default="", help="nur Saetze, auf die dieser regulaere Ausdruck passt")
    ap.add_argument("--profil", help="nur dieses Spiel")
    ap.add_argument("--anzahl", type=int, default=10)
    args = ap.parse_args()
    AUS.mkdir(parents=True, exist_ok=True)
    saetze = saetze_aus_protokoll(args.protokoll, args.suche, args.profil, args.anzahl) if args.protokoll else SAETZE
    if not saetze:
        sys.exit("Im Protokoll passt keine Ansage dazu")
    ergebnis = {"datum": time.strftime("%Y-%m-%d %H:%M"), "saetze": saetze, "stimmen": {}}

    # Vorlage fuer die klonenden Stimmen: ein Piper-Thorsten-Satz
    sr_p, piper = lade_piper()
    vorlage = AUS / "vorlage_thorsten_piper.wav"
    audio, _, _ = miss(piper, VORLAGE_TEXT)
    sf.write(vorlage, audio, sr_p)
    vorlage_b64 = base64.b64encode(vorlage.read_bytes()).decode("ascii")

    lader = {
        "piper": lambda: (sr_p, piper),
        "kokoro": lade_kokoro,
        "pocket": lambda: lade_pocket(vorlage),
        "pocket_klein_int8": lambda: lade_pocket(vorlage, "german", True),  # Jarvis-Messung #54
        "omnivoice": lambda: lade_http("http://127.0.0.1:8181/v1/tts", lambda t: {
            "text": t, "format": "wav", "language": "German",
            "references": [{"audio": vorlage_b64, "text": VORLAGE_TEXT}]}),
        "fish": lambda: lade_http("http://127.0.0.1:8180/v1/tts", lambda t: {
            "text": t, "format": "wav", "normalize": True, "streaming": False,
            "use_memory_cache": "on", "temperature": 0.8,
            "references": [{"audio": vorlage_b64, "text": "<|speaker:0|>" + VORLAGE_TEXT}]}),
    }
    for name in args.nur:
        print(f"== {name}", flush=True)
        try:
            t0 = time.perf_counter()
            sr, erzeuge = lader[name]()
            laden = time.perf_counter() - t0
            miss(erzeuge, "Test.")  # Aufwaermen, Referenz-Cache fuellen
            zeilen, stuecke = {}, []
            for key, text in saetze.items():
                audio, erster, gesamt = miss(erzeuge, text)
                rate = sr["sr"] if isinstance(sr, dict) else sr
                dauer = len(audio) / rate
                stuecke.append(audio)
                zeilen[key] = {"erster_ton_s": round(erster, 3), "gesamt_s": round(gesamt, 2),
                               "audio_s": round(dauer, 2), "faktor": round(gesamt / dauer, 3)}
                print(f"  {key:15s} erster Ton {erster:6.3f}s  gesamt {gesamt:5.2f}s  "
                      f"Audio {dauer:5.2f}s  Faktor {gesamt / dauer:.2f}", flush=True)
            pfad = hoerprobe(name, rate, stuecke)
            ergebnis["stimmen"][name] = {"laden_s": round(laden, 1), "sample_rate": rate,
                                         "saetze": zeilen, "hoerprobe": pfad.name}
        except Exception as e:  # noqa: BLE001 - eine Stimme darf ausfallen
            print(f"  FEHLER {type(e).__name__}: {e}", flush=True)
            ergebnis["stimmen"][name] = {"fehler": f"{type(e).__name__}: {e}"}
    pfad = AUS / f"ergebnis_{time.strftime('%Y%m%d_%H%M')}.json"
    pfad.write_text(json.dumps(ergebnis, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"-> {pfad}")


if __name__ == "__main__":
    main()
