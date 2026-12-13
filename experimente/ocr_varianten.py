"""OCR-Varianten auf einem Screenshot: volle Aufloesung, 960x540, nur unteres Drittel.

Spike aus der Spec-Phase, kein Anwendungscode. Ergebnisse in docs/messungen.md.

    python -I experimente/ocr_varianten.py testdaten/dragonball/oolong_wind.jpg

Braucht `rapidocr_onnxruntime` und `opencv-python`. Gemessen am 13.12.2026 mit der
venv aus D:/repos/LAN/film (RapidOCR-Standardmodelle, CPU).
"""
import sys
import time

import cv2
from rapidocr_onnxruntime import RapidOCR

ocr = RapidOCR()
img = cv2.imread(sys.argv[1])
h, w = img.shape[:2]
klein = cv2.resize(img, (960, 540), interpolation=cv2.INTER_AREA)
varianten = {
    "1920x1080 ganz": img,
    "960x540 ganz": klein,
    "960x540 unteres Drittel": klein[360:540, :],
    "1920x1080 unteres Drittel": img[720:1080, :],
}
ocr(klein)  # Aufwaermen
for name, bild in varianten.items():
    zeiten = []
    for _ in range(3):
        t = time.time()
        res, _ = ocr(bild)
        zeiten.append((time.time() - t) * 1000)
    texte = " | ".join(f"{txt} ({conf:.2f})" for _, txt, conf in (res or []))
    print(f"{name}: {min(zeiten):.0f}-{max(zeiten):.0f} ms -> {texte}")
