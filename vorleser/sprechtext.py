"""Text so umschreiben, dass Pocket ihn richtig spricht (Issue #42).

Gemessen am 20.12.2026 (docs/messungen.md), Whisper als Gegenprobe:
- Ziffern kann Pocket nicht: „7 Symbole“ klang in 24 von 24 Ansagen falsch („Kombole“,
  „Thrombole“). Als Wort kommt die Zahl richtig.
- Das Zeichen „…“ zerfaellt in drei unbekannte Bytes und verschluckt den Rest des Satzes oder wird
  Kauderwelsch. Als drei einzelne Punkte geht es.
- Drei Punkte mitten im Satz haelt Pocket oft fuer das Ende: „Also... ich... weiß nicht so recht...“
  brach in 9 von 12 Ansagen ab, mit Kommas in keiner. Vor einem grossen Buchstaben und am Ende
  bleiben sie stehen, dort stoeren sie kaum (1 Abbruch in 90).

Andere Engines (Fish, OmniVoice) koennen Ziffern selbst, deshalb steht das bei der Stimme und nicht
bei der Texterkennung. Im Protokoll steht beides: der gelesene und der gesprochene Text.
"""
from __future__ import annotations

import re

EINER = ["null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf",
         "zwölf", "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn"]
ZEHNER = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]

# Eine freistehende Zahl, auch mit Tausenderpunkt oder Komma. Nicht in Woertern wie „3D“, nicht als
# Teil von „10.30“ oder „3/10“: Dort ist unklar, wie es gesprochen werden soll.
ZAHL = re.compile(r"(?<![\w.,:/])(\d{1,3}(?:\.\d{3})+|\d{1,6})(?:,(\d{1,3}))?(?![\w/]|[.,:]\d)")


def zahlwort(n: int) -> str:
    """0 bis 999.999, wie man zaehlt: 1 = „eins“, 21 = „einundzwanzig“."""
    if not 0 <= n < 1_000_000:
        raise ValueError(n)
    if n < 20:
        return EINER[n]
    if n < 100:
        zehner, einer = divmod(n, 10)
        vorn = "" if einer == 0 else ("ein" if einer == 1 else EINER[einer]) + "und"
        return vorn + ZEHNER[zehner]
    teiler, name = (100, "hundert") if n < 1000 else (1000, "tausend")
    vorn, rest = divmod(n, teiler)
    wort = "ein" if vorn == 1 else zahlwort(vorn)
    if wort.endswith("eins"):
        wort = wort[:-1]  # 101.000 = „hunderteintausend“
    return wort + name + (zahlwort(rest) if rest else "")


def _zahl(m: re.Match) -> str:
    n = int(m[1].replace(".", ""))
    if n >= 1_000_000:
        return m[0]  # „1.000.000“ passt in ZAHL, aber nicht in zahlwort: lieber Ziffern als keine Ansage
    wort = zahlwort(n)
    if m[2]:
        return wort + " Komma " + " ".join(EINER[int(z)] for z in m[2])
    # „1 Rubin“: das Geschlecht ist unbekannt, „ein“ passt oefter als „eins“
    return "ein" if wort == "eins" and re.match(r"\s+[A-ZÄÖÜa-zäöü]", m.string[m.end():]) else wort


def sprechtext(text: str) -> str:
    text = text.replace("…", "...")
    text = re.sub(r"(?<=\w)\s*\.{2,}\s*(?=[a-zäöüß])", ", ", text)
    text = re.sub(r"(?<=\d)\s*%", " Prozent", text)
    return ZAHL.sub(_zahl, text)
