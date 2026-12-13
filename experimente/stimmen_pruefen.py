"""Verstaendlichkeit der Hoerproben aus stimmen_vergleich.py (Issue #4), maschinell geprueft.

Whisper liest jede hoerprobe_<stimme>.wav zurueck; gezaehlt wird die Wortfehlerrate gegen die
vier Saetze und ob die Umlaut-Woerter ankommen. Ersetzt nicht das Ohr, faengt aber
verschluckte Woerter und Kauderwelsch. CPU, int8, 4 Threads (nebenher kann ein Spiel laufen).

    ~/.venvs/jarvis/bin/python experimente/stimmen_pruefen.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from faster_whisper import WhisperModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stimmen_vergleich import AUS, SAETZE  # noqa: E402

UMLAUT_WOERTER = ["kampfkünstler", "höre", "über", "gehört", "östlichen", "ausgelöscht", "hätte"]


def woerter(text: str) -> list[str]:
    return re.findall(r"[a-zäöüß]+", text.lower())


def wer(ref: list[str], hyp: list[str]) -> float:
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[-1] / max(1, len(ref))


def main():
    modell = WhisperModel("mobiuslabsgmbh/faster-whisper-large-v3-turbo", device="cpu",
                          compute_type="int8", cpu_threads=4)
    soll = woerter(" ".join(SAETZE.values()))
    bericht = {}
    for wav in sorted(AUS.glob("hoerprobe_*.wav")):
        stimme = wav.stem.removeprefix("hoerprobe_")
        segmente, _ = modell.transcribe(str(wav), language="de", beam_size=5)
        text = " ".join(s.text.strip() for s in segmente)
        ist = woerter(text)
        fehlend = [w for w in UMLAUT_WOERTER if w not in ist]
        bericht[stimme] = {"wer": round(wer(soll, ist), 3), "umlaute_fehlen": fehlend, "text": text}
        print(f"{stimme:18s} WER {wer(soll, ist):.3f}  Umlaute fehlen: {fehlend or '-'}", flush=True)
    pfad = AUS / "asr_pruefung.json"
    pfad.write_text(json.dumps(bericht, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"-> {pfad}")


if __name__ == "__main__":
    main()
