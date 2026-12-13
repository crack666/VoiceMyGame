"""Texterkennung im Textbereich des Spielprofils: Kandidaten am Korpus (Issue #3). Spike.

Gelesen wird nur, was das Profil durchlaesst: der Textbereich der neun Dialogboxen aus
testdaten/faelle.yaml (die elf anderen Bilder fallen schon am Merkmal heraus, #7).

Kandidaten (alle CPU):
  v4_ch          RapidOCR 3 mit PP-OCRv4 ch (das alte Standardmodell, Ausgangslage)
  v6_tiny/small/medium   PP-OCRv6 mehrsprachig, Deutsch laut Modellkarte dabei
  v5_latin       PP-OCRv5 Erkennung "latin"
  windows        Windows.Media.Ocr mit de-DE (eingebaut, kinderbuch-pipeline nutzt sie)
Zu jedem Kandidaten zusaetzlich "+ Woerterbuch": Woerter ohne Umlaut gegen Varianten mit
Umlaut pruefen (wordfreq, Deutsch) und "lch" -> "Ich".

RapidOCR skaliert im Standard jedes Bild auf mindestens 736 px kurze Seite hoch
(Det.limit_type min). Der Textbereich ist 135 px hoch; darum laufen alle RapidOCR-Kandidaten
mit limit_type max auf 1100 px (keine Vergroesserung), v6_small zusaetzlich im Standard.

Umgebung (Windows, einmalig):
    uv venv --python 3.12 .venv
    uv pip install --python .venv\\Scripts\\python.exe rapidocr onnxruntime wordfreq pyyaml pillow numpy ^
        winrt-runtime winrt-Windows.Media.Ocr winrt-Windows.Graphics.Imaging ^
        winrt-Windows.Storage.Streams winrt-Windows.Globalization winrt-Windows.Foundation ^
        winrt-Windows.Foundation.Collections
Die PP-OCR-Modelle laedt RapidOCR beim ersten Lauf selbst. Windows-OCR braucht das
Sprachpaket de-DE.

    .venv\\Scripts\\python.exe experimente\\ocr_kandidaten.py [kandidat ...]
"""
from __future__ import annotations

import asyncio
import itertools
import json
import re
import statistics
import sys
import time
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")
UMLAUT = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "Ä": "A", "Ö": "O", "Ü": "U", "ß": "ss"})


# --- Text zusammensetzen ---

def zeilen_text(stuecke):
    """stuecke: (y_mitte, x_links, text). Bruchstuecke einer Zeile liegen in y nah beieinander."""
    zeilen = []
    for y, x, t in sorted(stuecke):
        if zeilen and abs(zeilen[-1][0] - y) <= 12:
            zeilen[-1][1].append((x, t))
        else:
            zeilen.append([y, [(x, t)]])
    return " ".join(" ".join(t for _, t in sorted(teile)) for _, teile in zeilen).strip()


# --- Kandidaten ---

def rapid(ocr_version, model_type, rec_lang=None, det_version=None, det_type=None, klein=True):
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
    params = {"Global.use_cls": False, "Global.log_level": "error",
              "Det.ocr_version": OCRVersion(det_version or ocr_version),
              "Det.model_type": ModelType(det_type or model_type),
              "Rec.ocr_version": OCRVersion(ocr_version), "Rec.model_type": ModelType(model_type)}
    if rec_lang:
        params["Rec.lang_type"] = LangRec(rec_lang)
    if klein:
        params.update({"Det.limit_type": "max", "Det.limit_side_len": 1100})
    ocr = RapidOCR(params=params)

    def lies(bgr):
        out = ocr(bgr)
        if out.boxes is None:
            return ""
        return zeilen_text([(float(np.mean(b[:, 1])), float(b[:, 0].min()), t.strip())
                            for b, t in zip(out.boxes, out.txts)])
    return lies


def windows():
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter
    engine = OcrEngine.try_create_from_language(Language("de-DE"))
    if engine is None:
        raise RuntimeError("Windows-OCR: Sprache de-DE nicht installiert")

    async def erkennen(bgr):
        h, w = bgr.shape[:2]
        bgra = np.dstack([bgr, np.full((h, w), 255, np.uint8)]).tobytes()
        schreiber = DataWriter()
        schreiber.write_bytes(bgra)
        bild = SoftwareBitmap.create_copy_from_buffer(schreiber.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                      w, h, BitmapAlphaMode.PREMULTIPLIED)
        res = await engine.recognize_async(bild)
        return " ".join(z.text for z in res.lines).strip()

    return lambda bgr: asyncio.run(erkennen(bgr))


KANDIDATEN = {
    "v4_ch": lambda: rapid("PP-OCRv4", "mobile", "ch"),
    "v6_tiny": lambda: rapid("PP-OCRv6", "tiny"),
    "v6_small": lambda: rapid("PP-OCRv6", "small"),
    "v6_small_standard": lambda: rapid("PP-OCRv6", "small", klein=False),
    "v6_medium": lambda: rapid("PP-OCRv6", "medium"),
    "v5_latin": lambda: rapid("PP-OCRv5", "mobile", "latin"),
    "windows": windows,
}


# --- Woerterbuch-Korrektur ---

def woerterbuch():
    from wordfreq import zipf_frequency

    def varianten(w):
        stellen = [i for i, c in enumerate(w.lower()) if c in "aou"]
        tausch = {"a": "ä", "o": "ö", "u": "ü"}
        for k in (1, 2):
            for wahl in itertools.combinations(stellen, k):
                z = list(w)
                for i in wahl:
                    neu = tausch[w[i].lower()]
                    z[i] = neu.upper() if w[i].isupper() else neu
                yield "".join(z)

    def korrigiere_wort(w):
        if w == "lch":
            return "Ich"
        if not re.fullmatch(r"[A-Za-zÄÖÜäöüß]+", w):
            return w
        basis = zipf_frequency(w.lower(), "de")
        beste, wert = w, basis
        for v in varianten(w):
            f = zipf_frequency(v.lower(), "de")
            if f > wert:
                beste, wert = v, f
        # Nur tauschen, wenn das Original kaum vorkommt und die Variante deutlich haeufiger ist
        return beste if beste != w and basis < 2.5 and wert - basis >= 1.0 else w

    return lambda text: re.sub(r"[A-Za-zÄÖÜäöüß]+", lambda m: korrigiere_wort(m.group(0)), text)


# --- Bewertung ---

def woerter(text):
    return re.findall(r"[a-zäöüß0-9]+", (text or "").lower())


def wer(soll, ist):
    d = list(range(len(ist) + 1))
    for i, r in enumerate(soll, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(ist, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[-1]


def bewerte(soll, ist):
    s, i = woerter(soll), woerter(ist)
    umlaut_woerter = [w for w in s if re.search("[äöüß]", w)]
    return {"fehler": wer(s, i), "woerter": len(s),
            "umlaut_woerter": len(umlaut_woerter),
            "umlaut_falsch": sum(1 for w in umlaut_woerter if w not in i),
            "exakt": s == i}


def main():
    profil = yaml.safe_load((REPO / "profile" / "dragonball.yaml").read_text(encoding="utf-8"))
    rechteck = profil["bereiche"][0]["text"]
    faelle = [f for f in yaml.safe_load((REPO / "testdaten" / "faelle.yaml").read_text(encoding="utf-8"))
              if f["art"] == "dialogbox"]
    x, y, b, h = rechteck
    bilder = [np.ascontiguousarray(np.asarray(Image.open(REPO / "testdaten" / f["bild"]).convert("RGB"))
                                   [y:y + h, x:x + b][:, :, ::-1]) for f in faelle]
    korrektur = woerterbuch()
    nur = sys.argv[1:] or list(KANDIDATEN)
    ergebnis = {"datum": time.strftime("%Y-%m-%d %H:%M"), "textbereich": rechteck, "kandidaten": {}}
    for name in nur:
        try:
            t0 = time.perf_counter()
            lies = KANDIDATEN[name]()
            laden = time.perf_counter() - t0
            lies(bilder[0])  # Aufwaermen
        except Exception as e:  # noqa: BLE001 - ein Kandidat darf ausfallen
            print(f"{name}: FEHLER {type(e).__name__}: {e}")
            ergebnis["kandidaten"][name] = {"fehler": f"{type(e).__name__}: {e}"}
            continue
        zeiten, roh, korr = [], [], []
        for f, bild in zip(faelle, bilder):
            t0 = time.perf_counter()
            text = lies(bild)
            zeiten.append(time.perf_counter() - t0)
            roh.append({"bild": f["bild"], "text": text, **bewerte(f["text"], text)})
            k = korrektur(text)
            korr.append({"text": k, **bewerte(f["text"], k)})

        def summe(liste):
            return {"wortfehler": f"{sum(r['fehler'] for r in liste)}/{sum(r['woerter'] for r in liste)}",
                    "umlaut_falsch": f"{sum(r['umlaut_falsch'] for r in liste)}/{sum(r['umlaut_woerter'] for r in liste)}",
                    "exakt": f"{sum(r['exakt'] for r in liste)}/{len(liste)}"}
        k = {"laden_s": round(laden, 1), "zeit_median_s": round(statistics.median(zeiten), 3),
             "zeit_max_s": round(max(zeiten), 3), "roh": summe(roh), "mit_woerterbuch": summe(korr),
             "faelle": [dict(r, korrigiert=c["text"]) for r, c in zip(roh, korr)]}
        ergebnis["kandidaten"][name] = k
        print(f"{name:18s} Median {k['zeit_median_s']:.3f}s max {k['zeit_max_s']:.3f}s | roh "
              f"Wortfehler {k['roh']['wortfehler']:6s} Umlaute falsch {k['roh']['umlaut_falsch']:5s} "
              f"exakt {k['roh']['exakt']} | +Wb {k['mit_woerterbuch']['wortfehler']:6s} "
              f"Umlaute {k['mit_woerterbuch']['umlaut_falsch']:5s} exakt {k['mit_woerterbuch']['exakt']}",
              flush=True)
    aus = REPO / "ausgabe" / "ocr"
    aus.mkdir(parents=True, exist_ok=True)
    pfad = aus / f"kandidaten_{time.strftime('%Y%m%d_%H%M')}.json"
    pfad.write_text(json.dumps(ergebnis, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"-> {pfad}")


if __name__ == "__main__":
    main()
