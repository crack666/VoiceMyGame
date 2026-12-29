"""„Warum liest er nicht?“ in Alltagssprache, und ob ein Textbereich den Text abschneidet.

Bis 24.12.2026 stand bei einer stummen Box in der Web-Oberflaeche nur „liest mit“; den Grund gab es nur
auf der Kommandozeile (python -m vorleser.diagnose)."""
from __future__ import annotations

import numpy as np

from .ocr import derselbe_text, vergleichstext
from .profil import Bereich, Profil, auswahl_finden, ausschnitt, box_da, merkmale_pruefen, name_vorn
from .tv import TvFehler


def _prozent(x: float) -> str:
    return f"{round(x * 100)} %"


def text_geht_weiter(ocr, rgb: np.ndarray, b: Bereich, profil: Profil, text: str) -> dict | None:
    """Liest noch einmal mit etwas mehr Platz links, rechts und unten (oben steht oft der Name). Kommt
    dabei Text dazu, schneidet der Bereich ab. Liefert den ganzen Text und ein passendes Rechteck."""
    breite, hoehe = profil.aufloesung
    x, y, w, h = b.text
    x0, x1 = max(0, x - round(breite * 0.05)), min(breite, x + w + round(breite * 0.15))
    unten = min(hoehe, y + h + round(hoehe * 0.06))
    kurz = vergleichstext(text)
    for rechteck in ([x0, y, x1 - x0, h], [x0, y, x1 - x0, unten - y]):
        mehr = ocr.lies(ausschnitt(rgb, rechteck, profil))
        lang = vergleichstext(mehr)
        # Drei Zeichen Unterschied: Eine Rahmenlinie liest die Erkennung manchmal als I oder l
        if len(lang) >= len(kurz) + 3 and (not kurz or kurz[:12] in lang):
            return {"text": mehr, "rechteck": rechteck}
    return None


def _box_fehlt(rgb: np.ndarray, b: Bereich, profil: Profil) -> tuple[float, str]:
    """(Naehe 0..1, Satz) zu einem Bereich, dessen Box nicht erkannt wird."""
    pruef = merkmale_pruefen(rgb, b, profil)
    grenzen = {m.name: m.mindestanteil for m in b.merkmale}
    saetze, naehe = [], [1.0]
    for m in pruef:
        if m["ok"]:
            continue
        if m["ausschluss"]:
            saetze.append(f"„{m['name']}“ ist zu sehen, und dann soll nichts vorgelesen werden")
            naehe.append(0.5)
        else:
            saetze.append(f"„{m['name']}“ passt nur zu {_prozent(m['anteil'])}, nötig sind {_prozent(grenzen[m['name']])}")
            naehe.append(m["anteil"] / max(grenzen[m["name"]], 0.01))
    if not saetze:
        saetze = ["keine Antwort ist hell umrahmt"]
    return min(naehe), "; ".join(saetze)


def warum_still(dienst) -> dict:
    """{"kurz": Grund, "rat": was hilft, "details": [...], "bild": liegt ein frisches Bild bereit?}"""
    v, s = dienst.vorleser, dienst.sprecher
    profil = v.profil

    def antwort(kurz, rat="", details=(), bild=False):
        return {"kurz": kurz, "rat": rat, "details": list(details), "bild": bild,
                "profil": profil.id if profil else None}

    if profil is None:
        return antwort("Das Vorlesen ist aus.", "Oben auf das Spiel tippen.")
    if v.pause:
        return antwort("Es ist Pause.", "Auf „Weiter“ tippen.")
    fehler = dienst.ladefehler
    for name, titel in (("ocr", "Texterkennung"), ("stimme", "Stimme")):
        if getattr(dienst, name) is None:
            if name in fehler:
                return antwort(f"Die {titel} ist nicht geladen: {fehler[name]}", "Den Dienst neu starten.")
            return antwort(f"Die {titel} lädt noch.", "Eine halbe Minute warten.")
    try:
        app = dienst.tv.vordergrund()
        if not app.startswith(v.eingang_praefix):
            return antwort(f"Am Fernseher läuft gerade {app or 'nichts'}, nicht die Konsole.",
                           "Am Fernseher auf den HDMI-Eingang der Konsole schalten.")
        _, rgb, _ = dienst.hole_bild()
    except TvFehler as e:
        return antwort(f"Der Fernseher antwortet nicht: {e}", "Ist er an? Er verbindet sich von selbst neu.")

    stumm = []
    if s.ausgabe is s.geraet and not s.geraet.hoert_jemand:
        stumm = ["Der Ton geht an ein Handy oder einen PC, aber dort ist die Seite nicht offen.",
                 "Bei „Ton“ wieder den Fernseher wählen oder „Hier hören“ antippen."]
    elif s.ausgabe is dienst.tv and dienst.tv.stumm:
        stumm = ["Der Ton am Fernseher ist abgeschaltet (VORLESER_TON=aus).",
                 "In der Datei .env auf an stellen und den Dienst neu starten."]
    details, da = [], []
    for b in profil.bereiche:
        if b.name in v.abgeschaltet:
            details.append(f"{b.name}: ausgeschaltet")
        elif box_da(rgb, b, profil):
            da.append(b)
        else:
            details.append(f"{b.name}: {_box_fehlt(rgb, b, profil)[1]}")
    if not da:
        an = [b for b in profil.bereiche if b.name not in v.abgeschaltet]
        if not an:
            return antwort("Alle Textarten sind ausgeschaltet.", "Oben die Haken wieder setzen.", details, True)
        naehe, satz = max((_box_fehlt(rgb, b, profil) for b in an), key=lambda x: x[0])
        return antwort(f"Auf dem Bild wird keine Dialogbox erkannt: {satz}.",
                       "Steht gerade eine Box da? Dann unten auf dem Bild ihr Merkmal neu aufziehen und speichern."
                       if naehe > 0 else "Steht gerade eine Box da, sieht sie anders aus als im Profil: "
                       "unten auf dem Bild Textbereich und Merkmal neu aufziehen.", details, True)
    if stumm:
        return antwort(stumm[0], stumm[1], details, True)
    if s.letzter_fehler:
        return antwort(f"Die letzte Ansage ist gescheitert: {s.letzter_fehler}",
                       "„Nochmal vorlesen“ antippen; hilft das nicht, den Dienst neu starten.", details, True)
    offen = False
    for b in da:  # Frage und Antworten stehen oft zugleich da
        text = dienst.ocr.lies(ausschnitt(rgb, auswahl_finden(rgb, b, profil) if b.auswahl else b.text, profil))
        if b.auswahl is None and not vergleichstext(text):
            weiter = text_geht_weiter(dienst.ocr, rgb, b, profil, text)
            return antwort("Die Box ist da, aber im Textbereich steht kein lesbarer Text.",
                           "Unten den Textbereich neu aufziehen." if weiter else "Vielleicht ist die Box noch leer.",
                           details, True)
        if not derselbe_text(v.gelesen(b.name), name_vorn(text)[1] if b.sprecher_im_text else text):
            offen = True
    if not offen:
        return antwort("Diese Box wurde schon vorgelesen.", "„Nochmal vorlesen“ antippen.", details, True)
    return antwort("Die Box ist erkannt und kommt gleich dran.", "Ein, zwei Sekunden warten.", details, True)
