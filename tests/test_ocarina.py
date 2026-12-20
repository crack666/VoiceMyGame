"""Ocarina of Time, Switch-2-Remake (Issue #40): Text ohne Kasten am goldenen Pfeil, halb
durchsichtige Kaesten vor bewegtem Bild, Antworten und Kaesten ohne Knopfhinweise."""
from conftest import REPO, StimmeAttrappe

from vorleser.ablauf import Sprecher, Vorleser, jpeg_zu_rgb
from vorleser.profil import Profil, Profilablage, ausschnitt, auswahl_finden, fingerabdruck, gleich_aussehend
from vorleser.tv import TvAttrappe

GALERIE = REPO / "testdaten" / "zeldaocarina"
TIPPT = "20261220-113414.jpg"         # „Du hast ein Symbol einer goldenen Skul“
PFEIL_UNTEN = "20261220-113416.jpg"   # derselbe Text fertig
PFEIL_OBEN = "20261220-113419.jpg"    # derselbe Text, Pfeil 6 Pixel hoeher
TAFEL = "20261220-113459.jpg"         # Steintafel im Kasten, Pfeil noch nicht da
MENUE = "20261220-114027.jpg"         # Inventar
# Navi, dreimal derselbe fertige Text, dahinter faehrt die Kamera
NAVI = ["20261220-115636.jpg", "20261220-115637.jpg", "20261220-115641.jpg"]
DARUNIA_TIPPT = "20261220-120544.jpg"
DARUNIA_FERTIG = "20261220-120547.jpg"  # mit rotem Wort
FRAGE = ["20261220-115725.jpg", "20261220-115805.jpg"]  # zwei Antworten, gewaehlt ist die obere
ZURUF = "20261220-120620.jpg"         # Kasten ohne Knopfhinweise
VERTONT = ["20261220-120258.jpg", "20261220-120340.jpg", "20261220-120400.jpg", "20261220-120459.jpg",
           "20261220-120501.jpg"]     # Untertitel deutsch vertonter Szenen

SYMBOL = "Du hast ein Symbol einer goldenen Skulltula erhalten!"
DODONGO = "Sieht der riesige tote Dodongo rot, öffnet sich der verborgene Pfad."
LICHT = "Mithilfe dieses Lichts kommen wir wieder nach draußen!"
FEE = "Und falls du es noch nicht gemacht hast, dann besuch doch mal die Große Fee am Gipfel des Todesbergs!"
BESTIE = "Wir sollten Darunia und den anderen erzählen, dass die Bestie besiegt wurde!"
ANTWORT = "Auf geht's!"
TEXTE = {TIPPT: "Du hast ein Symbol einer goldenen Skul", PFEIL_UNTEN: SYMBOL, PFEIL_OBEN: SYMBOL,
         TAFEL: DODONGO, MENUE: "Bombe", DARUNIA_TIPPT: "Und falls du es noch nicht gemacht hast, dann besuch doc",
         DARUNIA_FERTIG: FEE, ZURUF: "Warte mal, Link!", **dict.fromkeys(NAVI, LICHT),
         **dict.fromkeys(FRAGE, BESTIE), **dict.fromkeys(VERTONT, "Untertitel")}


class TextJeBild:
    """Liest je Galeriebild einen festen Text, erkannt am Ausschnitt des Textbereichs. Der gewaehlte
    Eintrag einer Antwortliste ist immer ANTWORT."""

    def __init__(self, profil, namen):
        self.texte, self.gelesen = {}, 0
        for name in namen:
            rgb = jpeg_zu_rgb((GALERIE / name).read_bytes())
            for b in profil.bereiche:
                rechteck = auswahl_finden(rgb, b, profil) if b.auswahl else b.text
                if rechteck:
                    self.texte[ausschnitt(rgb, rechteck, profil).tobytes()] = ANTWORT if b.auswahl else TEXTE[name]

    def lies(self, rgb):
        text = self.texte.get(rgb.tobytes(), "")
        self.gelesen += bool(text)
        return text


def lauf(folge, ausspielen=False):
    profil = Profilablage(REPO / "profile").lade("zeldaocarina")
    ocr = TextJeBild(profil, set(folge))
    tv, stimme = TvAttrappe(), StimmeAttrappe()
    v = Vorleser(tv, lambda: ocr, Sprecher(tv, lambda: stimme))
    v.profil = profil
    for name in folge:
        v.schritt(jpeg_zu_rgb((GALERIE / name).read_bytes()))
        if v.sprecher.faden:
            v.sprecher.faden.join(5)
        if ausspielen:
            tv.ausgespielt()
    v.gelesen = ocr.gelesen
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


def test_text_vor_bewegtem_bild_wird_sofort_und_einmal_gelesen():
    """Der Kasten ist halb durchsichtig, die Kamera faehrt. Verglichen wird nur die Schrift
    (schrift_ab), sonst waere jedes Bild neu und der Text kaeme erst, wenn die Kamera steht."""
    _, stimme, v = lauf(NAVI)
    assert stimme.texte == [LICHT]
    assert v.gelesen == 1  # auch die Texterkennung laeuft nur einmal
    b = v.profil.bereiche[0]
    ohne, mit = ([fingerabdruck(jpeg_zu_rgb((GALERIE / n).read_bytes()), b.text, v.profil, ab) for n in NAVI]
                 for ab in (None, b.schrift_ab))
    assert not gleich_aussehend(ohne[0], ohne[1]) and not gleich_aussehend(ohne[1], ohne[2])
    assert gleich_aussehend(mit[0], mit[1]) and gleich_aussehend(mit[0], mit[2])


def test_getippter_text_wird_erst_fertig_gelesen():
    _, stimme, _ = lauf([DARUNIA_TIPPT, DARUNIA_FERTIG])
    assert stimme.texte == []
    _, stimme, _ = lauf([DARUNIA_TIPPT, DARUNIA_FERTIG, DARUNIA_FERTIG])
    assert stimme.texte == [FEE]


def test_erst_die_frage_dann_die_gewaehlte_antwort():
    folge = [FRAGE[0], FRAGE[1], FRAGE[0], FRAGE[1]]
    _, stimme, v = lauf(folge)
    assert stimme.texte == [BESTIE]  # die Frage laeuft am TV noch, die Antwort wartet
    _, stimme, v = lauf(folge, ausspielen=True)
    assert stimme.texte == [BESTIE, ANTWORT]
    assert [e["bereich"] for e in v.verlauf] == ["Antworten", "Dialogbox"]


def test_kasten_ohne_knoepfe_ist_ein_zuruf():
    _, stimme, v = lauf([ZURUF, ZURUF, ZURUF])
    assert stimme.texte == ["Warte mal, Link!"]
    assert v.verlauf[0]["bereich"] == "Zurufe"


def test_vertonte_zwischensequenz_bleibt_stumm():
    """Die Untertitel stehen an der Stelle der Fundtexte, aber die Figuren sprechen selbst."""
    _, stimme, v = lauf([b for b in VERTONT for _ in range(2)])
    assert stimme.texte == [] and not v.verlauf


def test_schrift_ab_uebersteht_speichern():
    profil = Profilablage(REPO / "profile").lade("zeldaocarina")
    wieder = Profil.aus_dict("zeldaocarina", profil.als_dict())
    assert [b.schrift_ab for b in wieder.bereiche] == [160, 160, 160, None]
    assert "schrift_ab" not in profil.als_dict()["bereiche"][-1]
