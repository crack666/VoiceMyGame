"""Pokémon Let's Go (Issue #35): zwei Boxen, getippter Text, Name vorn im Text."""
import numpy as np
import pytest
from conftest import REPO, StimmeAttrappe

from vorleser.ablauf import Sprecher, Vorleser, jpeg_zu_rgb
from vorleser.profil import Profil, Profilablage, abweichung, ausschnitt, gleich_aussehend, name_vorn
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


# Zwei verschiedene Meldungen direkt nacheinander, im Mittel nur 1,8 auseinander (#35).
HABITAK = "20261215-160257.jpg"
MYRAPLA = "20261215-160258.jpg"


class TextJeBild:
    """Liest je Galeriebild einen festen Text, erkannt am Ausschnitt des Textbereichs."""

    def __init__(self, bereich, texte):
        profil = Profilablage(REPO / "profile").lade("pokemongopikachu")
        b = next(x for x in profil.bereiche if x.name == bereich)
        self.texte = {}
        for name, text in texte.items():
            rgb = jpeg_zu_rgb((GALERIE / name).read_bytes())
            self.texte[ausschnitt(rgb, b.text, profil).tobytes()] = text

    def lies(self, rgb):
        return self.texte.get(rgb.tobytes(), "")


def test_zwei_meldungen_nacheinander_werden_beide_gelesen():
    ocr = TextJeBild("Meldungen", {HABITAK: "Habitak erreicht Lv. 6!", MYRAPLA: "Myrapla erreicht Lv. 7!"})
    _, stimme, _ = lauf(ocr, [HABITAK, HABITAK, MYRAPLA, MYRAPLA])
    assert stimme.texte == ["Habitak erreicht Lv. 6!", "Myrapla erreicht Lv. 7!"]


def test_wenige_stark_geaenderte_zellen_sind_neuer_text():
    a = np.full((16, 64), 190, dtype=np.float32)
    rauschen = a + np.random.default_rng(1).normal(0, 2, a.shape).astype(np.float32)
    assert gleich_aussehend(a, rauschen)
    buchstaben = a.copy()
    buchstaben[5:8, 30:32] = 60  # sechs Zellen: ein, zwei neue Buchstaben
    assert abweichung(a, buchstaben) < 4  # der Mittelwert allein sah hier keinen Unterschied
    assert not gleich_aussehend(a, buchstaben)
    assert not gleich_aussehend(a, None)
