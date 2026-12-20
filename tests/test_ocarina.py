"""Ocarina of Time, Switch-2-Remake (Issue #40): Text ohne Kasten, erkannt am goldenen Pfeil."""
from conftest import REPO, StimmeAttrappe

from vorleser.ablauf import Sprecher, Vorleser, jpeg_zu_rgb
from vorleser.profil import Profilablage, ausschnitt
from vorleser.tv import TvAttrappe

GALERIE = REPO / "testdaten" / "zeldaocarina"
TIPPT = "20261220-113414.jpg"         # „Du hast ein Symbol einer goldenen Skul“
PFEIL_UNTEN = "20261220-113416.jpg"   # derselbe Text fertig
PFEIL_OBEN = "20261220-113419.jpg"    # derselbe Text, Pfeil 6 Pixel hoeher
TAFEL = "20261220-113459.jpg"         # Steintafel im Kasten, Pfeil noch nicht da
MENUE = "20261220-114027.jpg"         # Inventar

SYMBOL = "Du hast ein Symbol einer goldenen Skulltula erhalten!"
DODONGO = "Sieht der riesige tote Dodongo rot, öffnet sich der verborgene Pfad."


class TextJeBild:
    """Liest je Galeriebild einen festen Text, erkannt am Ausschnitt des Textbereichs."""

    def __init__(self, profil, texte):
        self.texte = {}
        for name, text in texte.items():
            rgb = jpeg_zu_rgb((GALERIE / name).read_bytes())
            for b in profil.bereiche:
                self.texte[ausschnitt(rgb, b.text, profil).tobytes()] = text

    def lies(self, rgb):
        return self.texte.get(rgb.tobytes(), "")


def lauf(folge):
    profil = Profilablage(REPO / "profile").lade("zeldaocarina")
    ocr = TextJeBild(profil, {TIPPT: "Du hast ein Symbol einer goldenen Skul", PFEIL_UNTEN: SYMBOL,
                              PFEIL_OBEN: SYMBOL, TAFEL: DODONGO, MENUE: "Bombe"})
    tv, stimme = TvAttrappe(), StimmeAttrappe()
    v = Vorleser(tv, lambda: ocr, Sprecher(tv, lambda: stimme))
    v.profil = profil
    for name in folge:
        v.schritt(jpeg_zu_rgb((GALERIE / name).read_bytes()))
        if v.sprecher.faden:
            v.sprecher.faden.join(5)
    return tv, stimme, v


def test_fundtext_erst_mit_pfeil_und_nur_einmal():
    """Beim Tippen fehlt der Pfeil. Ist er da, genuegt ein Bild; sein Wippen bricht nichts ab."""
    tv, stimme, v = lauf([TIPPT, TIPPT, PFEIL_UNTEN, PFEIL_OBEN, PFEIL_UNTEN])
    assert stimme.texte == [SYMBOL]
    assert [a["abgebrochen"] for a in tv.ansagen] == [False]
    assert v.verlauf[0]["bereich"] == "Fundtexte"


def test_tafel_im_kasten_und_menue():
    """Der Kasten braucht zwei gleiche Bilder, aber keinen Pfeil. Das Inventar hat an der Stelle des
    Y-Knopfs einen B-Knopf und wird trotzdem nicht gelesen."""
    _, stimme, v = lauf([MENUE, MENUE, TAFEL])
    assert stimme.texte == []
    _, stimme, v = lauf([MENUE, MENUE, TAFEL, TAFEL])
    assert stimme.texte == [DODONGO]
    assert v.verlauf[0]["bereich"] == "Dialogbox"
