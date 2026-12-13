"""Sichtet einen Mitschnitt: Aenderung im Dialogbereich je Bild, OCR, gleiche Boxen gruppiert.

Spike der Spec-Phase, kein Anwendungscode.

    python -I experimente/korpus_sichten.py aufnahmen/<stempel> [--y0 700]

Schreibt sichtung.jsonl in den Aufnahmeordner und druckt die Boxen mit Bildbereich.
`diff` ist die mittlere Grauwert-Differenz des Bereichs zum Vorbild (0-255): so sieht
die Aenderungserkennung aus, die im Betrieb vor der OCR steht.
Braucht rapidocr_onnxruntime, opencv-python, numpy (z. B. venv aus D:/repos/LAN/film).
"""
import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Konsole steht sonst auf cp1252, "！" bricht ab
    ap = argparse.ArgumentParser()
    ap.add_argument("ordner")
    ap.add_argument("--y0", type=int, default=700, help="Oberkante des Bereichs in 1080p")
    args = ap.parse_args()
    ordner = Path(args.ordner)
    ocr = RapidOCR()
    vorher = None
    zeilen = []
    t_start = time.time()
    for bild in sorted(ordner.glob("*.jpg")):
        img = cv2.imread(str(bild))
        bereich = img[args.y0:, :]
        grau = cv2.cvtColor(bereich, cv2.COLOR_BGR2GRAY).astype(np.int16)
        diff = float(np.abs(grau - vorher).mean()) if vorher is not None else None
        vorher = grau
        t = time.time()
        res, _ = ocr(img)  # ganzes Bild: Ausschnitt ist bei RapidOCR nicht schneller
        ms = round((time.time() - t) * 1000)
        texte = [txt for box, txt, conf in (res or []) if min(p[1] for p in box) >= args.y0]
        zeilen.append({"n": int(bild.stem), "diff": None if diff is None else round(diff, 2),
                       "ocr_ms": ms, "text": " ".join(texte)})
    with open(ordner / "sichtung.jsonl", "w", encoding="utf-8") as f:
        for z in zeilen:
            f.write(json.dumps(z, ensure_ascii=False) + "\n")

    # gleiche Texte hintereinander zu Boxen zusammenfassen
    gruppen = []
    for z in zeilen:
        if gruppen and gruppen[-1]["text"] == z["text"]:
            gruppen[-1]["bis"] = z["n"]
        else:
            gruppen.append({"von": z["n"], "bis": z["n"], "text": z["text"]})
    print(f"{len(zeilen)} Bilder, {len(gruppen)} Abschnitte, "
          f"OCR gesamt {time.time() - t_start:.0f} s")
    for g in gruppen:
        print(f"{g['von']:4d}-{g['bis']:4d}  {g['text'][:150] or '(kein Text)'}")


if __name__ == "__main__":
    main()
