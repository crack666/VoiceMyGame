"""Texterkennung im Textbereich: PP-OCRv6 small ueber RapidOCR (Wahl und Messung: #3)."""
from __future__ import annotations

import re

import numpy as np


def zeilen_text(stuecke) -> str:
    """stuecke: (y_mitte, x_links, text). Bruchstuecke einer Zeile liegen in y nah beieinander."""
    zeilen: list[list] = []
    for y, x, t in sorted(stuecke):
        if zeilen and abs(zeilen[-1][0] - y) <= 12:
            zeilen[-1][1].append((x, t))
        else:
            zeilen.append([y, [(x, t)]])
    return " ".join(" ".join(t for _, t in sorted(teile)) for _, teile in zeilen).strip()


def saeubern(text: str) -> str:
    """Kleinigkeiten, die beim Vorlesen stoeren: Leerzeichen vor Satzzeichen, "lch" statt "Ich".
    Dazu Lesefehler aus Ocarina of Time (#42): ein Symbol neben dem Text, das als einzelner
    Buchstabe hinter dem letzten Satz landet („Du wirst stolz sein! C“), zwei statt drei Punkte
    und verschluckte Leerzeichen („bitten,auf“, „derSuche“)."""
    text = re.sub(r"\s+", " ", (text or "").replace("…", "...")).strip()
    text = re.sub(r"\s+([.,!?;:])", r"\1", text)
    text = re.sub(r"(?<=[.!?])\s+[A-ZÄÖÜ]$", "", text)
    text = re.sub(r"(?<!\.)\.\.(?!\.)", "...", text)
    text = re.sub(r",(?=[A-Za-zÄÖÜäöü])", ", ", text)
    text = re.sub(r"(?<=[a-zäöüß])(?=[A-ZÄÖÜ])", " ", text)
    text = re.sub(r"(?<![A-Za-zÄÖÜäöüß])lch(?![A-Za-zÄÖÜäöüß])", "Ich", text)
    return text


def vergleichstext(text: str | None) -> str:
    """Fuer "derselbe Text?": nur Buchstaben und Ziffern, klein."""
    return re.sub(r"[^0-9a-zäöüß]+", "", (text or "").lower())


# Zeichen, die die Erkennung von Bild zu Bild verwechselt: Punkte ueber Umlauten, l/I/1, O/0
VERWECHSELT = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "b", "i": "l", "1": "l", "0": "o"})


def derselbe_text(a: str | None, b: str | None) -> bool:
    """Steht in der Box noch dasselbe, auch wenn die Erkennung ein Zeichen anders liest? Sonst faengt die
    Ansage mitten im Satz von vorn an. Echte Unterschiede, auch eine andere Zahl, bleiben verschieden."""
    return vergleichstext(a).translate(VERWECHSELT) == vergleichstext(b).translate(VERWECHSELT)


class Texterkennung:
    def __init__(self):
        from rapidocr import ModelType, OCRVersion, RapidOCR
        self._ocr = RapidOCR(params={
            "Global.use_cls": False, "Global.log_level": "error",
            "Det.ocr_version": OCRVersion.PPOCRV6, "Det.model_type": ModelType.SMALL,
            "Rec.ocr_version": OCRVersion.PPOCRV6, "Rec.model_type": ModelType.SMALL,
            # Nicht hochskalieren: Standard waere mindestens 736 px kurze Seite, das macht den
            # 135 px hohen Ausschnitt langsamer und ungenauer (messungen.md 18:38).
            "Det.limit_type": "max", "Det.limit_side_len": 1920,
        })

    def lies(self, rgb: np.ndarray) -> str:
        if rgb.size == 0:
            return ""
        bgr = np.ascontiguousarray(rgb[:, :, ::-1])
        out = self._ocr(bgr)
        if out.boxes is None:
            return ""
        return saeubern(zeilen_text([(float(np.mean(b[:, 1])), float(b[:, 0].min()), t.strip())
                                     for b, t in zip(out.boxes, out.txts)]))
