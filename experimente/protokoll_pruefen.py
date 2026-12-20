"""Sucht Versprecher im Protokoll der Ansagen (Issue #42): Whisper liest den Ton zurueck, der zum
TV ging, und die Ansagen, die am weitesten vom Text abweichen, stehen oben.

    ~/.venvs/jarvis/bin/python experimente/protokoll_pruefen.py [--tag 2026-12-20] [--profil zeldaocarina]

Nur CPU (int8), nichts wird vorgelesen. Verglichen werden Buchstaben und Ziffern, nicht Satzzeichen
und Abstaende. Namen wie „Skulltula“ schreibt Whisper anders und stehen deshalb auch mit oben:
Die Liste ist ein Hinweis, wo man in der Web-Oberflaeche hinhoert, kein Urteil. Ansagen, die
jemand weggedrueckt hat, bevor der ganze Text erzeugt war, bleiben aussen vor.
"""
from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from vorleser.ocr import vergleichstext  # noqa: E402
from vorleser.protokoll import lies_tag, tagesordner  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ordner", type=Path, default=REPO / "protokoll")
    ap.add_argument("--tag", help="JJJJ-MM-TT, sonst alle")
    ap.add_argument("--profil", help="nur dieses Spiel")
    ap.add_argument("--unter", type=float, default=0.9, help="nur Ansagen mit weniger Uebereinstimmung")
    args = ap.parse_args()

    ansagen = []
    for tag in [args.tag] if args.tag else [p.name for p in tagesordner(args.ordner)]:
        for e in lies_tag(args.ordner, tag):
            wav = args.ordner / tag / f"{e['id']}.wav"
            if wav.is_file() and not e.get("ton_unvollstaendig") and (not args.profil or e["profil"] == args.profil):
                ansagen.append((e, wav))
    if not ansagen:
        sys.exit("Keine Ansage mit Ton im Protokoll")

    from faster_whisper import WhisperModel
    modell = WhisperModel("mobiuslabsgmbh/faster-whisper-large-v3-turbo", device="cpu",
                          compute_type="int8", cpu_threads=4, num_workers=2)

    def lies(eintrag):
        e, wav = eintrag
        segmente, _ = modell.transcribe(str(wav), language="de", beam_size=5, condition_on_previous_text=False)
        gehoert = " ".join(s.text.strip() for s in segmente)
        return SequenceMatcher(None, vergleichstext(e["text"]), vergleichstext(gehoert)).ratio(), e, gehoert

    with ThreadPoolExecutor(2) as pool:
        ergebnis = sorted(pool.map(lies, ansagen), key=lambda x: x[0])
    auffaellig = [x for x in ergebnis if x[0] < args.unter]
    for gleich, e, gehoert in auffaellig:
        print(f"{gleich * 100:3.0f} %  {e['id']}  {e['profil']}, Stimme {e.get('stimme') or 'Standard'}, {e.get('ton_s')} s\n"
              f"       Text:    {e['text']}\n       gehoert: {gehoert}")
    print(f"{len(ergebnis)} Ansagen geprueft, {len(auffaellig)} unter {args.unter * 100:.0f} % Uebereinstimmung")


if __name__ == "__main__":
    main()
