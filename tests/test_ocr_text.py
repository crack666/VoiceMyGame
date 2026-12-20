"""Glaettung des erkannten Texts vor dem Vorlesen. Alle Beispiele stammen aus dem Verlauf vom
20.12.2026 (Ocarina of Time, Issue #42), ausser den Faellen, die unveraendert bleiben muessen."""
import pytest
from conftest import faelle

from vorleser.ocr import saeubern


@pytest.mark.parametrize("gelesen, richtig", [
    ("Geht sofort los! Du wirst stolz sein! C", "Geht sofort los! Du wirst stolz sein!"),
    ("Wie ich sehe, besitzt du bereits 7 Symbole.. C", "Wie ich sehe, besitzt du bereits 7 Symbole..."),
    ("Hm? Ich heiß doch Bodo..", "Hm? Ich heiß doch Bodo..."),
    ("Noch nicht …", "Noch nicht..."),
    ("Halte nach seltsamen Orten Ausschau.. Goldene Skulltulas verstecken sich gern!",
     "Halte nach seltsamen Orten Ausschau... Goldene Skulltulas verstecken sich gern!"),
    ("dich darum zu bitten,auf deinen Abenteuern", "dich darum zu bitten, auf deinen Abenteuern"),
    ("der dir auf derSuche nach goldenen Skulltulas hilft?", "der dir auf der Suche nach goldenen Skulltulas hilft?"),
])
def test_lesefehler(gelesen, richtig):
    assert saeubern(gelesen) == richtig


@pytest.mark.parametrize("text", [
    "Einen... gruseligen Hinweis, vielleicht?", "Drücke A", "Vitamin C", "Das kostet 3,50 Rubine.",
    "Um 10.30 Uhr.", "Muten-Roshi", "KP", "Was?! Nein!!",
])
def test_bleibt_wie_es_ist(text):
    assert saeubern(text) == text


def test_soll_texte_bleiben_wie_sie_sind():
    # „gut ...“ steht in faelle.yaml mit Leerzeichen; das zog saeubern schon immer zusammen
    texte = [f["text"].replace(" ...", "...") for f in faelle() if f.get("text")]
    assert len(texte) > 10
    assert [saeubern(t) for t in texte] == texte
