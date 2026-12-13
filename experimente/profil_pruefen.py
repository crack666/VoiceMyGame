"""Prueft ein Spielprofil gegen die Testfaelle (Issue #7). Spike der Spec-Phase.

Je Testbild: Passen die Merkmale (ist die Box da)? Wenn ja: Texterkennung nur im Textbereich.
Erwartet wird Text genau bei art "dialogbox" (Sprechblasen und Untertitel bleiben laut
Entscheidung vom 13.12.2026 aussen vor), sonst nichts.

Gezaehlt wird die Wortfehlerrate gegen den Text aus faelle.yaml, einmal woertlich und einmal
mit gefalteten Umlauten (ä->a usw.). Bleibt nur die gefaltete Rate stehen, liegen die
Fehler allein an den Umlauten, also bei der Texterkennung (#3), nicht am Profil.

    D:\\repos\\LAN\\film\\.venv\\Scripts\\python.exe experimente\\profil_pruefen.py [profile/dragonball.yaml]
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import yaml
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

REPO = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")


def ausschnitt(bild, rechteck):
    x, y, b, h = rechteck
    return bild[y:y + h, x:x + b]


def merkmal_anteil(bild, m):
    px = ausschnitt(bild, m["rechteck"]).reshape(-1, 3).astype(np.int32)
    abstand = np.sqrt(((px - np.array(m["farbe"])) ** 2).sum(axis=1))
    return float((abstand <= m["toleranz"]).mean())


def lies(ocr, bild, rechteck):
    res, _ = ocr(np.ascontiguousarray(ausschnitt(bild, rechteck)[:, :, ::-1]))  # RapidOCR will BGR
    # Zeilen nach Mittelpunkt gruppieren: Bruchstuecke einer Zeile liegen in y wenige Pixel
    # auseinander. (Runden auf 20-px-Raster trennte sie, wenn sie eine Rastergrenze teilten.)
    stuecke = sorted(((sum(p[1] for p in r[0]) / 4, min(p[0] for p in r[0]), r[1].strip()) for r in res or []))
    zeilen = []
    for y, x, t in stuecke:
        if zeilen and abs(zeilen[-1][0] - y) <= 12:
            zeilen[-1][1].append((x, t))
        else:
            zeilen.append([y, [(x, t)]])
    return " ".join(" ".join(t for _, t in sorted(teile)) for _, teile in zeilen).strip()


def woerter(text, falten=False):
    t = (text or "").lower()
    if falten:
        t = t.translate(str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"}))
    return re.findall(r"[a-zäöüß0-9]+", t)


def wer(soll, ist):
    d = list(range(len(ist) + 1))
    for i, r in enumerate(soll, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(ist, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[-1] / max(1, len(soll))


def main():
    profil_pfad = REPO / (sys.argv[1] if len(sys.argv) > 1 else "profile/dragonball.yaml")
    profil = yaml.safe_load(profil_pfad.read_text(encoding="utf-8"))
    faelle = yaml.safe_load((REPO / "testdaten" / "faelle.yaml").read_text(encoding="utf-8"))
    ocr = RapidOCR()
    bereich = profil["bereiche"][0]
    ergebnis = {"datum": time.strftime("%Y-%m-%d %H:%M"), "profil": profil_pfad.name, "faelle": []}
    for f in faelle:
        bild = np.asarray(Image.open(REPO / "testdaten" / f["bild"]).convert("RGB"))
        t0 = time.perf_counter()
        anteile = [merkmal_anteil(bild, m) for m in bereich["merkmale"]]
        da = all(a >= m["mindestanteil"] for a, m in zip(anteile, bereich["merkmale"]))
        t_merkmal = time.perf_counter() - t0
        text, t_ocr = None, None
        if da:
            t0 = time.perf_counter()
            text = lies(ocr, bild, bereich["text"])
            t_ocr = time.perf_counter() - t0
        soll = f["text"] if f["art"] == "dialogbox" else None
        zeile = {"bild": f["bild"], "art": f["art"], "merkmale": [round(a, 2) for a in anteile],
                 "box_da": da, "erwartet_box": soll is not None, "text": text,
                 "merkmal_ms": round(t_merkmal * 1000, 1), "ocr_s": round(t_ocr, 3) if t_ocr else None}
        if soll is not None and text is not None:
            zeile["wer"] = round(wer(woerter(soll), woerter(text)), 3)
            zeile["wer_umlaute_gefaltet"] = round(wer(woerter(soll, True), woerter(text, True)), 3)
        ergebnis["faelle"].append(zeile)
        status = "ok " if da == (soll is not None) else "FALSCH"
        print(f"{status} {f['bild'].split('/')[1]:28s} {f['art']:11s} Merkmale {zeile['merkmale']}  "
              f"WER {zeile.get('wer', '-')}  gefaltet {zeile.get('wer_umlaute_gefaltet', '-')}")
        if text:
            print(f"      {text}")
    aus = REPO / "ausgabe" / "profil"
    aus.mkdir(parents=True, exist_ok=True)
    pfad = aus / f"pruefung_{profil_pfad.stem}_{time.strftime('%Y%m%d_%H%M')}.json"
    pfad.write_text(json.dumps(ergebnis, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"-> {pfad}")


if __name__ == "__main__":
    main()
