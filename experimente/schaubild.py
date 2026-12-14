"""Schaubild fuer die README: ein Galeriebild mit den erkannten Bereichen und dem, was vorgelesen wird.

    .venv\\Scripts\\python.exe -m experimente.schaubild

Die Rechtecke kommen aus dem Profil und aus auswahl_finden, nicht von Hand. Die Texte sind das,
was die Texterkennung auf genau diesem Bild liest (gemessen 13.12.2026, Mitschnitt 23:10).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from vorleser.ablauf import jpeg_zu_rgb
from vorleser.profil import Profilablage, auswahl_finden

REPO = Path(__file__).resolve().parents[1]
BILD = REPO / "testdaten" / "zelda-totk" / "20261213-231103.jpg"
ZIEL = REPO / "docs" / "bilder" / "zelda-erkannt.jpg"
FRAGE = "Ein normales Bett kostet 20 Rubine. Ein Mahlon-Bett 50 Rubine."
ANTWORT = "Normales Bett."

BLAU = (64, 156, 255)
TUERKIS = (20, 200, 190)
GELB = (255, 200, 40)


def schrift(groesse: int, fett: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype("C:/Windows/Fonts/" + ("seguisb.ttf" if fett else "segoeui.ttf"), groesse)


def lautsprecher(d: ImageDraw.ImageDraw, x: int, y: int, farbe, g: int = 26):
    d.rectangle([x, y + g * 0.32, x + g * 0.3, y + g * 0.68], fill=farbe)
    d.polygon([(x + g * 0.3, y + g * 0.32), (x + g * 0.62, y), (x + g * 0.62, y + g),
               (x + g * 0.3, y + g * 0.68)], fill=farbe)
    for r in (0.25, 0.45):
        d.arc([x + g * 0.62 - g * r, y + g * 0.5 - g * r * 1.4, x + g * 0.62 + g * r * 1.6,
               y + g * 0.5 + g * r * 1.4], -50, 50, fill=farbe, width=3)


def schild(d: ImageDraw.ImageDraw, x: int, y: int, text: str, farbe, schrift_):
    l, o, r, u = d.textbbox((x, y), text, font=schrift_)
    d.rounded_rectangle([l - 10, o - 6, r + 10, u + 8], 8, fill=(0, 0, 0, 190))
    d.text((x, y), text, font=schrift_, fill=farbe)


def main():
    profil = Profilablage(REPO / "profile").lade("zelda-totk")
    dialog, antworten = profil.bereiche
    rgb = jpeg_zu_rgb(BILD.read_bytes())
    gewaehlt = auswahl_finden(rgb, antworten, profil)
    assert gewaehlt is not None, "kein gewaehlter Eintrag gefunden"

    bild = Image.fromarray(rgb).convert("RGBA")
    ebene = Image.new("RGBA", bild.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ebene)
    klein, gross = schrift(28, True), schrift(34)

    def kasten(r, farbe, breite=5):
        x, y, w, h = r
        d.rounded_rectangle([x - 8, y - 8, x + w + 8, y + h + 8], 14, outline=farbe + (255,), width=breite)

    kasten(dialog.text, BLAU)
    for m in dialog.merkmale:
        if m.art == "kante":
            x, y, w, h = m.rechteck
            d.line([x, y + h // 2, x + w, y + h // 2], fill=TUERKIS + (255,), width=4)
    kasten(gewaehlt, GELB)

    x, y, w, h = dialog.text
    schild(d, x, y - 125, "Dialogue: found by its top and bottom edge", BLAU, klein)
    gx, gy, gw, gh = gewaehlt
    text = "Selected answer: read when the cursor moves"
    breite = d.textbbox((0, 0), text, font=klein)[2]
    schild(d, gx + gw - breite, gy - 70, text, GELB, klein)  # ueber dem Eintrag, rechtsbuendig

    # Was gesprochen wird, oben als Untertitel
    for i, (text, farbe) in enumerate([(FRAGE, BLAU), (ANTWORT, GELB)]):
        oy = 40 + i * 70
        l, o, r, u = d.textbbox((110, oy), text, font=gross)
        d.rounded_rectangle([40, o - 14, r + 24, u + 16], 12, fill=(0, 0, 0, 200))
        lautsprecher(d, 58, oy + 6, farbe + (255,), 34)
        d.text((110, oy), text, font=gross, fill=(255, 255, 255))

    ergebnis = Image.alpha_composite(bild, ebene).convert("RGB").resize((1600, 900), Image.LANCZOS)
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    ergebnis.save(ZIEL, quality=88)
    print(ZIEL, ZIEL.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
