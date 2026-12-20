import re
import time

import pytest
from conftest import REPO, StimmeAttrappe, faelle, jpeg

from vorleser.ablauf import Sprecher, Vorleser
from vorleser.stimme import STILLE_SCHWELLE, stille_vorn_kappen
from vorleser.tv import TvAttrappe, TvFehler

A = "dragonball/oolong_wind.jpg"
B = "dragonball/umlaute_kampfkuenstler.jpg"
LEER = "dragonball/kampf_anzeige.jpg"
BLASE = "dragonball/zwei_blasen.jpg"


def baue(ocr, tv=None):
    tv = tv or TvAttrappe()
    stimme = StimmeAttrappe()
    sprecher = Sprecher(tv, lambda: stimme)
    return tv, stimme, sprecher, Vorleser(tv, lambda: ocr, sprecher)


def schritte(vorleser, profil, bilder, folge):
    vorleser.profil = profil
    for name in folge:
        vorleser.schritt(bilder[name])
        if vorleser.sprecher.faden:
            vorleser.sprecher.faden.join(5)


def soll(name):
    return next(f["text"] for f in faelle() if f["bild"] == name)


def test_box_wird_einmal_gelesen(dragonball, bilder, ocr_attrappe):
    """Muss 6: dieselbe Box nur einmal, auch wenn sie lange steht."""
    tv, stimme, _, v = baue(ocr_attrappe)
    schritte(v, dragonball, bilder, [LEER, A, A, A, A])
    assert stimme.texte == [soll(A)]
    assert len(tv.ansagen) == 1 and tv.ansagen[0]["eingabe_zu"] and tv.ansagen[0]["bytes"] > 0
    assert ocr_attrappe.aufrufe == 2  # Text und Name, danach nichts mehr


def test_naechste_box_bricht_ab(dragonball, bilder, ocr_attrappe):
    """Muss 5: Weiterklicken bricht die laufende Ansage ab und liest die neue Box."""
    tv, stimme, _, v = baue(ocr_attrappe)
    schritte(v, dragonball, bilder, [A, B])
    assert stimme.texte == [soll(A), soll(B)]
    assert [a["abgebrochen"] for a in tv.ansagen] == [True, False]


def test_box_weg_bricht_ab(dragonball, bilder, ocr_attrappe):
    tv, _, _, v = baue(ocr_attrappe)
    schritte(v, dragonball, bilder, [A, LEER])
    assert tv.ansagen[0]["abgebrochen"]
    assert v.verlauf[0]["art"] == "abgebrochen"


def test_box_weg_nach_dem_ausspielen_bricht_nichts_ab(dragonball, bilder, ocr_attrappe):
    tv, _, _, v = baue(ocr_attrappe)
    schritte(v, dragonball, bilder, [A])
    tv.ausgespielt()
    schritte(v, dragonball, bilder, [LEER])
    assert not tv.ansagen[0]["abgebrochen"]
    assert v.verlauf[0]["art"] == "vorgelesen"


def test_dieselbe_box_spaeter_wieder(dragonball, bilder, ocr_attrappe):
    """Spricht das Kind die Figur erneut an, kommt dieselbe Box wieder und wird wieder gelesen."""
    _, stimme, _, v = baue(ocr_attrappe)
    schritte(v, dragonball, bilder, [A, LEER, A])
    assert stimme.texte == [soll(A), soll(A)]


def test_sprechblasen_und_hud_werden_nicht_gelesen(dragonball, bilder, ocr_attrappe):
    """Muss 3 und Vorgabe: nur Dialogboxen."""
    tv, stimme, _, v = baue(ocr_attrappe)
    rest = [f["bild"] for f in faelle() if f["art"] != "dialogbox"]
    schritte(v, dragonball, bilder, rest)
    assert stimme.texte == [] and tv.ansagen == [] and ocr_attrappe.aufrufe == 0


def test_stabil_bilder_wartet(dragonball, bilder, ocr_attrappe):
    from copy import deepcopy
    profil = deepcopy(dragonball)
    profil.bereiche[0].stabil_bilder = 2
    _, stimme, _, v = baue(ocr_attrappe)
    schritte(v, profil, bilder, [A, B])
    assert stimme.texte == []
    schritte(v, profil, bilder, [B])
    assert stimme.texte == [soll(B)]


def test_ohne_ocr_wird_spaeter_gelesen(dragonball, bilder, ocr_attrappe):
    holder = {"ocr": None}
    tv = TvAttrappe()
    stimme = StimmeAttrappe()
    sprecher = Sprecher(tv, lambda: stimme)
    v = Vorleser(tv, lambda: holder["ocr"], sprecher)
    schritte(v, dragonball, bilder, [A])
    assert stimme.texte == []
    holder["ocr"] = ocr_attrappe
    schritte(v, dragonball, bilder, [A])
    assert stimme.texte == [soll(A)]


def warte(bedingung, sekunden=5.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return False


def test_schleife_liest_am_hdmi_eingang(dragonball, ocr_attrappe):
    tv = TvAttrappe([jpeg(LEER), jpeg(A)])
    _, stimme, _, v = baue(ocr_attrappe, tv)
    v.takt = 0.01
    v.an(dragonball)
    try:
        assert warte(lambda: stimme.texte == [soll(A)])
        assert v.status == "liest mit"
    finally:
        v.aus()
    assert v.status == "aus" and v.profil is None


class TvAus(TvAttrappe):
    """Wie der TV im Standby: kein Kanal, jeder Zugriff scheitert mit dem kurzen Grund."""
    verbunden = False
    letzter_fehler = "aus oder im Standby (Connection timed out)"

    def __init__(self):
        super().__init__([jpeg(A)])
        self.verbunden = False

    def vordergrund(self, timeout=6.0):
        raise TvFehler(self.letzter_fehler)

    screenshot = vordergrund


def test_tv_aus_wiederholt_den_grund_nicht(dragonball, ocr_attrappe):
    """#29: Die Vorlesen-Kachel sagt nur, worauf sie wartet; den Grund nennt die Fernseher-Kachel."""
    _, stimme, _, v = baue(ocr_attrappe, TvAus())
    v.takt = 0.01
    v.an(dragonball)
    try:
        assert warte(lambda: v.status == "wartet auf den Fernseher")
    finally:
        v.aus()
    assert stimme.texte == []


def test_schleife_ohne_hdmi_liest_nichts(dragonball, ocr_attrappe):
    """Muss 7: Bei Netflix oder Fernsehen liest nichts mit, selbst wenn das Profil an ist."""
    tv = TvAttrappe([jpeg(A)], app="netflix")
    _, stimme, _, v = baue(ocr_attrappe, tv)
    v.takt = 0.01
    v.an(dragonball)
    try:
        assert warte(lambda: v.status.startswith("pausiert"))
        time.sleep(0.1)
    finally:
        v.aus()
    assert tv.screenshots == 0 and stimme.texte == []


def test_stille_vorn_wird_gekappt():
    import numpy as np
    rate = 1000
    stuecke = [np.zeros(300, np.float32), np.r_[np.zeros(50), np.full(50, 0.5)].astype(np.float32),
               np.full(100, 0.1, np.float32)]
    raus = np.concatenate(list(stille_vorn_kappen(iter(stuecke), rate)))
    # 30 ms Vorlauf vor dem ersten lauten Sample, danach alles
    assert len(raus) == 30 + 50 + 100
    assert np.abs(raus[:30]).max() <= STILLE_SCHWELLE
    assert raus[30] == pytest.approx(0.5)


@pytest.mark.skipif(not (REPO / "aufnahmen" / "20261213-163154").exists(), reason="Mitschnitt nur lokal")
def test_mitschnitt_liest_jede_box_einmal(dragonball, ocr_attrappe):
    """Spielt den 5-Minuten-Mitschnitt (Issue #2) Bild fuer Bild durch. Ohne echte OCR wird nur
    gezaehlt: Jede neue Box loest genau eine Erkennung aus, nie zwei Ansagen nacheinander mit
    demselben Fingerabdruck."""
    from vorleser.ablauf import jpeg_zu_rgb
    tv, _, _, v = baue(ocr_attrappe)
    v.profil = dragonball
    bilder = sorted((REPO / "aufnahmen" / "20261213-163154").glob("*.jpg"))
    boxen = 0
    vorher = False
    for p in bilder:
        rgb = jpeg_zu_rgb(p.read_bytes())
        v.schritt(rgb)
        da = v._zustaende["Dialogbox"].da
        boxen += da and not vorher
        vorher = da
    # Erkennungen: mindestens eine je Erscheinen der Box, hoechstens wenige mehr (Seitenwechsel)
    assert ocr_attrappe.aufrufe >= boxen
    assert ocr_attrappe.aufrufe <= 3 * boxen + 5


@pytest.mark.skipif(not __import__("importlib").util.find_spec("rapidocr"), reason="rapidocr fehlt")
def test_echte_texterkennung_liest_alle_dialogboxen(dragonball, bilder):
    """Muss 2 mit der echten Erkennung (PP-OCRv6 small): wortgleich mit faelle.yaml."""
    from vorleser.ocr import Texterkennung
    ocr = Texterkennung()
    tv, stimme, _, v = baue(ocr)
    for f in faelle():
        schritte(v, dragonball, bilder, [f["bild"], LEER])
    def woerter(t):
        return re.findall(r"[a-zäöüß0-9]+", t.lower())
    gelesen = [woerter(t) for t in stimme.texte]
    erwartet = [woerter(f["text"]) for f in faelle() if f["art"] == "dialogbox"]
    assert gelesen == erwartet


def test_stimme_je_figur(dragonball, bilder, ocr_attrappe):
    """Issue #18: der Name waehlt die Stimme, der Verlauf zeigt beides."""
    tv, stimme, _, v = baue(ocr_attrappe)
    folge = ["dragonball/briefs_einkaeufe.jpg", LEER, "dragonball/frau_luft.jpg", LEER, A,
             LEER, "dragonball/yajirobi_einzeilig.jpg"]
    schritte(v, dragonball, bilder, folge)
    assert stimme.stimmen == ["alt", "frau", "mann", "mann"]
    gelesen = [(e["sprecher"], e["stimme"]) for e in reversed(v.verlauf) if e["art"] == "vorgelesen"]
    assert gelesen == [("Dr. Briefs", "alt"), ("Frau mit Angst vor Bevölkerungsschwund", "frau"),
                       ("Oolong", "mann"), ("Yajirobi", "mann")]


def test_fehler_der_stimme_sperrt_die_naechste_ansage_nicht():
    """Wirft die Engine mitten im Satz, gilt die Ansage als beendet. Sonst wartete eine Antwortliste
    (#25) ewig auf sie, und niemand saehe den Grund."""
    class Kaputt:
        rate = 24000

        def sprich(self, text, stimme=None):
            yield b"\0\0" * 100
            raise RuntimeError("Modell kaputt")

    tv = TvAttrappe()
    sprecher = Sprecher(tv, lambda: Kaputt())
    sprecher.sprich("Hallo", bereich="Dialogbox", warten=True)
    assert not sprecher.beschaeftigt(ausser="Antworten")
    assert "Modell kaputt" in sprecher.letzter_fehler
    assert tv.ansagen[0]["abgebrochen"]  # der TV wartet nicht auf den Rest
