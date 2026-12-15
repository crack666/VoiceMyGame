"""Pokémon Let's Go (Issue #35): zwei Boxen, getippter Text, Name vorn im Text."""
import pytest
from conftest import REPO, StimmeAttrappe

from vorleser.ablauf import Sprecher, Vorleser, jpeg_zu_rgb
from vorleser.profil import Profil, Profilablage, name_vorn
from vorleser.tv import TvAttrappe

GALERIE = REPO / "testdaten" / "pokemongopikachu"
DIALOG = "20261215-160210.jpg"   # Lukas auf der Route
KAMPF = "20261215-160023.jpg"    # Pokémon-Trainer Lukas setzt Evoli ein!
NICHTS = "20261215-160013.jpg"   # Pokémon-Bildschirm im Kampf


@pytest.mark.parametrize("text,erwartet", [
    ("Lukas: Hey, du strahlst ja über beide Ohren!", ("Lukas", "Hey, du strahlst ja über beide Ohren!")),
    ("Prof. Eich: Willkommen!", ("Prof. Eich", "Willkommen!")),
    ("Pokémon-Trainer Lukas: Los geht's!", ("Pokémon-Trainer Lukas", "Los geht's!")),
    ("Klasse! Nidoran wurde gefangen!", ("", "Klasse! Nidoran wurde gefangen!")),
    ("Lukas:", ("", "Lukas:")),  # noch beim Tippen: kein Text nach dem Namen
    ("Es ist 10:30 Uhr.", ("", "Es ist 10:30 Uhr.")),
    ("Wenn wir so weitermachen: Liga!", ("", "Wenn wir so weitermachen: Liga!")),
])
def test_name_vorn(text, erwartet):
    assert name_vorn(text) == erwartet


def test_sprecher_im_text_bleibt_beim_speichern():
    d = {"name": "P", "bereiche": [{"name": "B", "text": [0, 0, 10, 10], "sprecher_im_text": True,
                                    "merkmale": [{"name": "M", "rechteck": [0, 0, 5, 5], "farbe": [1, 2, 3],
                                                  "mindestanteil": 0.5}]}]}
    p = Profil.aus_dict("p", d)
    assert p.bereiche[0].sprecher_im_text
    assert p.als_dict()["bereiche"][0]["sprecher_im_text"] is True
    d["bereiche"][0].pop("sprecher_im_text")
    assert "sprecher_im_text" not in Profil.aus_dict("p", d).als_dict()["bereiche"][0]


class FesteOcr:
    """Liest in jedem Ausschnitt denselben Text und zaehlt die Aufrufe."""

    def __init__(self, text):
        self.text, self.aufrufe = text, 0

    def lies(self, rgb):
        self.aufrufe += 1
        return self.text


def lauf(ocr, folge):
    profil = Profilablage(REPO / "profile").lade("pokemongopikachu")
    stimme = StimmeAttrappe()
    v = Vorleser(TvAttrappe(), lambda: ocr, Sprecher(TvAttrappe(), lambda: stimme))
    gehoert = []
    v.figur_gehoert = lambda pid, name: gehoert.append((pid, name))
    v.profil = profil
    weiter(v, folge)
    return v, stimme, gehoert


def weiter(v, folge):
    for name in folge:
        v.schritt(jpeg_zu_rgb((GALERIE / name).read_bytes()))
        if v.sprecher.faden:
            v.sprecher.faden.join(5)


def test_name_vorn_wird_nicht_vorgelesen_aber_gemerkt():
    ocr = FesteOcr("Lukas: Hey, du strahlst ja über beide Ohren, Florian!")
    v, stimme, gehoert = lauf(ocr, [DIALOG, DIALOG, DIALOG])
    assert stimme.texte == ["Hey, du strahlst ja über beide Ohren, Florian!"]
    assert gehoert == [("pokemongopikachu", "Lukas")]
    assert v.verlauf[0]["sprecher"] == "Lukas" and v.verlauf[0]["bereich"] == "Dialogbox"
    assert ocr.aufrufe == 1  # nur der Text: kein eigener Leseausschnitt fuer den Namen


def test_kampftext_wird_gelesen_wenn_er_steht():
    """Der Text wird getippt: Erst das zweite gleiche Bild liest (stabil_bilder 2)."""
    ocr = FesteOcr("Pokémon-Trainer Lukas setzt Evoli ein!")
    v, stimme, gehoert = lauf(ocr, [NICHTS, KAMPF])
    assert stimme.texte == []
    weiter(v, [KAMPF])
    assert stimme.texte == ["Pokémon-Trainer Lukas setzt Evoli ein!"]
    assert v.verlauf[0]["bereich"] == "Kampftext" and not gehoert
