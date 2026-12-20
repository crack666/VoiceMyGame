"""Screenshot holen und mit einem Spielprofil abgleichen (Issue #16).

Fuer den Fall „die Box steht da, aber es wird nicht vorgelesen“: zeigt je Merkmal, wie viel
der Farbe es findet, sucht bei einem durchgefallenen Merkmal die Farbe ober- und unterhalb
und schlaegt ein Rechteck vor, erkennt den Text und speichert Rohbild und markiertes Bild.

    python -m vorleser.diagnose                      # Bild ueber den laufenden Dienst holen
    python -m vorleser.diagnose --bild datei.jpg     # vorhandenes Bild pruefen
    python -m vorleser.diagnose --profil dragonball --kein-ocr

Screenshots sind am TV unsichtbar; es wird nichts vorgelesen.
Exit-Code: 0 = mindestens ein Bereich erkannt, 1 = keiner, 2 = kein Bild.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

from .ablauf import jpeg_zu_rgb
from .profil import (Profilablage, auswahl_finden, ausschnitt, merkmal_suchen, merkmale_pruefen,
                     name_vorn, skaliert)

REPO = Path(__file__).resolve().parent.parent
GRUEN, ROT, BLAU, GELB, LILA = (40, 200, 90), (230, 40, 40), (47, 95, 208), (255, 220, 0), (142, 68, 173)


def hole_vom_dienst(url: str) -> bytes:
    anfrage = urllib.request.Request(url.rstrip("/") + "/api/screenshot", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(anfrage, timeout=20) as antwort:
        antwort.read()
    with urllib.request.urlopen(url.rstrip("/") + "/api/screenshot.jpg", timeout=10) as antwort:
        return antwort.read()


def kasten(zeichnung, profil, bild, rechteck, farbe, breite=3):
    x, y, w, h = skaliert(rechteck, profil, bild)
    zeichnung.rectangle([x, y, x + w - 1, y + h - 1], outline=farbe, width=breite)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profil", default="dragonball", help="Profil-ID (Dateiname ohne .yaml)")
    ap.add_argument("--profile", type=Path, default=REPO / "profile", help="Ordner der Profile")
    ap.add_argument("--bild", type=Path, help="Bilddatei statt Screenshot vom Dienst")
    ap.add_argument("--dienst", default="http://localhost:8770", help="Adresse des laufenden Vorlesers")
    ap.add_argument("--ausgabe", type=Path, default=REPO / "ausgabe" / "diagnose")
    ap.add_argument("--kein-ocr", action="store_true", help="Text nicht erkennen (schneller)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    stempel = time.strftime("%Y%m%d-%H%M%S")
    if args.bild:
        daten, herkunft = args.bild.read_bytes(), str(args.bild)
    else:
        try:
            daten, herkunft = hole_vom_dienst(args.dienst), f"TV-Screenshot ueber {args.dienst}"
        except (urllib.error.URLError, OSError) as e:
            print(f"Kein Bild vom Dienst ({args.dienst}): {e}")
            print("Laeuft der Container? Sonst: --bild <datei>")
            return 2
    bild = jpeg_zu_rgb(daten)
    args.ausgabe.mkdir(parents=True, exist_ok=True)
    roh = args.ausgabe / f"{stempel}.jpg"
    roh.write_bytes(daten)
    profil = Profilablage(args.profile).lade(args.profil)
    print(f"Bild:   {herkunft}, {bild.shape[1]}x{bild.shape[0]}, gespeichert als {roh}")
    print(f"Profil: {profil.name} ({args.profile / (profil.id + '.yaml')})")

    ocr = None
    if not args.kein_ocr:
        from .ocr import Texterkennung
        ocr = Texterkennung()

    markiert = Image.fromarray(bild)
    zeichnung = ImageDraw.Draw(markiert)
    alle_da = False  # Exit 0, sobald irgendein Bereich eine Box hat
    texte = []
    for b in profil.bereiche:
        ergebnisse = merkmale_pruefen(bild, b, profil)
        rechteck = auswahl_finden(bild, b, profil) if b.auswahl else b.text
        da = all(m["ok"] for m in ergebnisse) and rechteck is not None
        alle_da |= da
        print(f"\nBereich {b.name}: Box {'ERKANNT' if da else 'NICHT erkannt'}")
        if b.auswahl:
            kasten(zeichnung, profil, bild, b.auswahl.spalte, GELB, 2)
            print(f"  Auswahl: {'gewaehlter Eintrag y ' + str(rechteck[1]) + '-' + str(rechteck[1] + rechteck[3]) if rechteck else 'kein hell umrahmter Eintrag'}")
        if rechteck is not None:
            kasten(zeichnung, profil, bild, rechteck, BLAU)
        if b.sprecher:
            kasten(zeichnung, profil, bild, b.sprecher, LILA, 2)
        for m, e in zip(b.merkmale, ergebnisse):
            kasten(zeichnung, profil, bild, m.rechteck, GRUEN if e["ok"] else ROT)
            if m.ausschluss:
                print(f"  {m.name:16s} {e['anteil'] * 100:5.1f} %  (Ausschluss ab {m.mindestanteil * 100:.0f} %)  "
                      f"{'ok, nicht da' if e['ok'] else 'IST DA: Menue o. ae., nicht vorlesen'}")
                continue
            if m.art == "kante":
                print(f"  {m.name:16s} {e['anteil'] * 100:5.1f} %  der Spalten (mind. {m.mindestanteil * 100:.0f} %)  "
                      f"{'ok' if e['ok'] else 'FAELLT DURCH'}   Kante {m.dunkel} dunkler, Faktor {m.faktor}")
                continue
            print(f"  {m.name:16s} {e['anteil'] * 100:5.1f} %  (mind. {m.mindestanteil * 100:.0f} %)  "
                  f"{'ok' if e['ok'] else 'FAELLT DURCH'}   sucht y {m.rechteck[1]}-{m.rechteck[1] + m.rechteck[3] - 1}")
            if e["ok"]:
                continue
            fund = merkmal_suchen(bild, m, profil)
            if not fund["zeilen"]:
                print(f"    Farbe {m.farbe} auch 30 px darueber und darunter nicht gefunden: "
                      "keine Box, oder eine andere Art Box (dann den Menschen fragen).")
                continue
            z = fund["zeilen"]
            v = fund["vorschlag"]
            print(f"    Farbe gefunden in den Zeilen y {z[0]}-{z[-1]}: die Box ist verrutscht.")
            print(f"    Vorschlag (deckt alte und neue Lage): rechteck: {v['rechteck']}, "
                  f"mindestanteil: {v['mindestanteil']}  (hier jetzt {v['anteil_jetzt'] * 100:.0f} %)")
            for y in z:
                y_bild = int(round(y * bild.shape[0] / profil.aufloesung[1]))
                x0, _, w, _ = skaliert(m.rechteck, profil, bild)
                zeichnung.line([x0, y_bild, x0 + w, y_bild], fill=GELB, width=1)
        if ocr is not None and rechteck is not None:
            t0 = time.perf_counter()
            text = ocr.lies(ausschnitt(bild, rechteck, profil))
            dauer_ms = (time.perf_counter() - t0) * 1000
            name, text = name_vorn(text) if b.sprecher_im_text else ("", text)
            texte.append((da, text))
            if name:
                print(f"  Name (wird nicht vorgelesen): {name}")
            print(f"  Text ({dauer_ms:.0f} ms): {text or '(nichts erkannt)'}")
            if text and not da:
                print("  -> Text ist da, die Box gilt aber als nicht da: Merkmale anpassen (Vorschlag oben).")

    # Vorgelesen werden nur Bereiche mit Box; ist keine erkannt, hilft der Text aus allen weiter.
    texte = [t for da, t in texte if t and (da or not alle_da)]
    pfad_markiert = args.ausgabe / f"{stempel}_markiert.jpg"
    markiert.save(pfad_markiert, quality=90)
    print(f"\nMarkiertes Bild: {pfad_markiert}")
    print("  blau = Textbereich, gruen/rot = Merkmal passt/faellt durch, gelb = gefundene Linie, lila = Name")
    print("\nAls Testfall: Bild nach testdaten/<spiel>/<name>.jpg kopieren und in testdaten/faelle.yaml:")
    print(f"- bild: <spiel>/<name>.jpg\n  aufgenommen: \"{time.strftime('%Y-%m-%d %H:%M')}\"\n"
          f"  art: {'dialogbox' if texte else '<dialogbox|sprechblase|untertitel|uebergang|keine>'}\n"
          f"  text: {json.dumps(' '.join(texte) or None, ensure_ascii=False)}")
    return 0 if alle_da else 1


if __name__ == "__main__":
    sys.exit(main())
