"""Was beim Durchspielen am 24.12.2026 hakte: die Endpunkte und die Schleife dahinter."""
import copy
import shutil
import time

import numpy as np
import pytest
from conftest import REPO, StimmeAttrappe, jpeg
from fastapi.testclient import TestClient

from vorleser.ablauf import Sprecher, Vorleser, jpeg_zu_rgb
from vorleser.ocr import derselbe_text
from vorleser.profil import Bereich, Merkmal, Profil, Profilablage
from vorleser.tv import TvAttrappe, TvFehler
from vorleser.warum import text_geht_weiter
from vorleser.web import Dienst, erzeuge_app

A = "dragonball/oolong_wind.jpg"
B = "dragonball/umlaute_kampfkuenstler.jpg"
LEER = "dragonball/kampf_anzeige.jpg"


@pytest.fixture
def umgebung(tmp_path, ocr_attrappe):
    shutil.copy(REPO / "profile" / "dragonball.yaml", tmp_path / "dragonball.yaml")
    tv = TvAttrappe([jpeg(A)])
    stimme = StimmeAttrappe()
    dienst = Dienst(tv, Profilablage(tmp_path), lambda: ocr_attrappe, lambda: stimme, takt=0.01)
    dienst.lade_modelle(warten=True)
    with TestClient(erzeuge_app(dienst)) as client:
        yield client, dienst, tv, stimme, tmp_path
    dienst.vorleser.aus()


def warte(bedingung, sekunden=5.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return False


# --- Getippter Text und Lesefehler ---

class OcrFolge:
    def __init__(self, texte):
        self.texte = list(texte)

    def lies(self, rgb):
        return self.texte.pop(0)


def folge(texte, muster, stabil=1):
    """Je Takt ein Bild; gleiche Zahl in muster = gleiches Bild."""
    profil = Profil("x", "X", [200, 100], [Bereich("Dialogbox", [0, 0, 200, 50], [
        Merkmal("Rand", [0, 90, 200, 10], [0, 0, 0])], stabil_bilder=stabil)])
    stimme = StimmeAttrappe()
    s = Sprecher(TvAttrappe(), lambda: stimme)
    v = Vorleser(s.tv, lambda: ocr, s)
    ocr = OcrFolge(texte)
    v.profil = profil
    for m in muster:
        rgb = np.zeros((100, 200, 3), np.uint8)
        rgb[:50, :m * 20] = 200
        v.schritt(rgb)
        if s.faden:
            s.faden.join(5)
    return stimme.texte, v


def test_getippter_text_faengt_nicht_bei_jedem_stueck_von_vorn_an():
    ganz = "Schau mal, dort hinten am Bach sitzt er ja!"
    texte, v = folge(["Schau mal,", "Schau mal, dort hinten", ganz, "Oh, ein Igel."],
                     [1, 2, 3, 4, 4, 6, 6])
    assert texte == ["Schau mal,", ganz, "Oh, ein Igel."]
    assert [e["art"] for e in v.verlauf].count("getippt") == 1


def test_neue_box_ist_kein_getippter_text():
    texte, _ = folge(["Ja.", "Ja, gerne!", "Komm mit."], [1, 3, 5])
    assert texte == ["Ja.", "Ja, gerne!", "Komm mit."]


def test_schwankende_erkennung_liest_nicht_doppelt():
    texte, _ = folge(["Schöne Hölle, Ingo!", "Schone Hölle, lngo!"], [1, 3])
    assert texte == ["Schöne Hölle, Ingo!"]


def test_andere_zahl_ist_ein_anderer_text():
    assert not derselbe_text("Du hast 3 Rubine.", "Du hast 4 Rubine.")
    assert not derselbe_text("Geh nach links.", "Geh nach rechts.")
    assert not derselbe_text("", "Hallo")


# --- Pause, Nochmal, Stimme ---

def test_pause_haelt_das_vorlesen_an(dragonball, bilder, ocr_attrappe):
    stimme = StimmeAttrappe()
    tv = TvAttrappe()
    s = Sprecher(tv, lambda: stimme)
    v = Vorleser(tv, lambda: ocr_attrappe, s)
    v.profil = dragonball
    v.schritt(bilder[A])
    s.faden.join(5)
    v.pausieren(True)
    assert tv.ansagen[0]["abgebrochen"] and v.status == "Pause"
    v.schritt(bilder[A])
    v.pausieren(False)  # dieselbe Box steht noch: weiterlesen, nicht von vorn erzeugen
    assert len(tv.ansagen) == 2 and len(stimme.texte) == 1
    v.pausieren(True)
    v.schritt(bilder[B])  # weitergeklickt: der Rest des alten Satzes ist hinfaellig
    assert len(stimme.texte) == 1
    v.pausieren(False)
    assert len(tv.ansagen) == 2
    v.schritt(bilder[B])
    s.faden.join(5)
    assert len(stimme.texte) == 2


def test_nochmal_mit_neuer_stimme(umgebung):
    client, dienst, tv, stimme, _ = umgebung
    assert client.post("/api/nochmal", json={}).status_code == 409
    client.post("/api/an", json={"id": "dragonball"})
    assert warte(lambda: stimme.texte)
    letzte = client.get("/api/zustand").json()["letzte"]
    assert letzte["sprecher"] == "Oolong" and letzte["stimme"] == "mann"
    dienst.ablage.ordne_zu("dragonball", figur="Oolong", stimme="kind")
    dienst.vorleser.profil_tauschen(dienst.ablage.lade_zum_lesen("dragonball"))
    assert client.get("/api/zustand").json()["letzte"]["stimme"] == "kind"
    assert client.post("/api/nochmal", json={}).json() == {"ok": True}
    dienst.sprecher.faden.join(5)
    assert stimme.stimmen == ["mann", "kind"] and stimme.texte[0] == stimme.texte[1]


# --- Tempo, Lautstaerke, Ausgabe ---

def test_klang_bleibt_ueber_neustarts(umgebung):
    client, dienst, tv, stimme, ordner = umgebung
    r = client.post("/api/klang", json={"tempo": 0.8, "lautstaerke": 1.5, "ausgabe": "geraet"}).json()
    assert (r["tempo"], r["lautstaerke"], r["ausgabe"], r["hoert_jemand"]) == (0.8, 1.5, "geraet", False)
    for falsch in ({"tempo": 3}, {"lautstaerke": "laut"}, {"tempo": True}, {"ausgabe": "radio"}):
        assert client.post("/api/klang", json=falsch).status_code == 422
    neu = Dienst(TvAttrappe(), Profilablage(ordner), None, None)
    assert (neu.sprecher.tempo, neu.sprecher.lautstaerke) == (0.8, 1.5)
    assert neu.sprecher.ausgabe is neu.tv  # nach einem Neustart spricht wieder der Fernseher
    (ordner / "einstellungen.json").write_text('{"tempo": 99, "lautstaerke": null}', encoding="utf-8")
    assert Profilablage(ordner).einstellungen() == {"tempo": 1.0, "lautstaerke": 1.0}


def test_mithoeren_ueber_die_schnittstelle(umgebung):
    client, dienst, tv, stimme, _ = umgebung
    client.post("/api/klang", json={"ausgabe": "geraet"})
    client.post("/api/probe", json={"text": "Hallo"})
    r = client.get("/api/mithoeren?nr=0&gilt=false").json()
    assert r == {"nr": 1, "gilt": True} and tv.ansagen == []
    assert client.get("/api/mithoeren/1.wav").content[:4] == b"RIFF"
    client.post("/api/still", json={})
    assert client.get("/api/mithoeren/1.wav").status_code == 404


# --- Warum liest er nicht? ---

def frage(client):
    r = client.post("/api/warum", json={}).json()
    return r["kurz"] + " " + r["rat"]


def test_warum_der_reihe_nach(umgebung):
    client, dienst, tv, stimme, _ = umgebung
    tv.stumm = False
    assert "Vorlesen ist aus" in frage(client)
    client.post("/api/an", json={"id": "dragonball"})
    assert warte(lambda: stimme.texte)
    assert "schon vorgelesen" in frage(client)
    client.post("/api/pause", json={"an": True})
    assert "Pause" in frage(client)
    client.post("/api/pause", json={"an": False})
    tv.bilder = [jpeg(LEER)]
    text = frage(client)
    assert "keine Dialogbox" in text and "Rahmen" in text and "nötig sind 20 %" in text
    tv.bilder, tv.stumm = [jpeg(A)], True
    assert "VORLESER_TON=aus" in frage(client)
    dienst.sprecher.waehle_ausgabe("geraet")
    assert "Seite nicht offen" in frage(client)
    tv.app = "netflix"
    assert "Konsole" in frage(client)
    tv.app = "com.webos.app.hdmi4"

    def weg(timeout=6.0):
        raise TvFehler("aus oder im Standby")
    tv.vordergrund = weg
    assert "aus oder im Standby" in frage(client)


def test_warum_ohne_stimme(umgebung):
    client, dienst, *_ = umgebung
    client.post("/api/an", json={"id": "dragonball"})
    dienst.stimme = None
    assert "lädt noch" in frage(client)
    dienst.ladefehler["stimme"] = "OSError: Modell fehlt"
    assert "Modell fehlt" in frage(client)


class OcrMitLage:
    """Woerter mit fester x-Lage in einer Zeile bei y 10-20; liest nur, was ganz im Ausschnitt liegt."""
    WORTE = [(20, 60, "Hallo"), (70, 110, "du"), (120, 180, "Igel")]

    def lies(self, rgb):
        ganz = rgb if rgb.base is None else rgb.base
        x0 = (rgb.__array_interface__["data"][0] - ganz.__array_interface__["data"][0]) % ganz.strides[0] // 3
        return " ".join(w for a, b, w in self.WORTE if a >= x0 and b <= x0 + rgb.shape[1])


def test_abgeschnittener_text_faellt_beim_einrichten_auf():
    rgb = np.zeros((100, 400, 3), np.uint8)
    b = Bereich("Dialogbox", [15, 5, 130, 30], [])
    p = Profil("x", "X", [400, 100], [b])
    ocr = OcrMitLage()
    r = text_geht_weiter(ocr, rgb, b, p, "Hallo du")
    assert r["text"] == "Hallo du Igel"
    b2 = Bereich("Dialogbox", r["rechteck"], [])
    assert text_geht_weiter(ocr, rgb, b2, p, "Hallo du Igel") is None


def test_pruefen_meldet_den_abgeschnittenen_text(umgebung):
    client, dienst, *_ = umgebung
    client.post("/api/screenshot", json={})
    profil = client.get("/api/profile/dragonball").json()
    b = client.post("/api/pruefen", json={"profil": copy.deepcopy(profil)}).json()["bereiche"][0]
    assert b["text"] and b["geht_weiter"] is None


@pytest.mark.skipif(not __import__("importlib").util.find_spec("rapidocr"), reason="rapidocr fehlt")
def test_abgeschnitten_mit_echter_erkennung(dragonball):
    """Kein Fehlalarm bei passendem Bereich, Treffer bei zu schmalem."""
    from vorleser.ocr import Texterkennung
    ocr = Texterkennung()
    rgb = jpeg_zu_rgb(jpeg(A))
    b = copy.deepcopy(dragonball.bereiche[0])
    from vorleser.profil import ausschnitt
    assert text_geht_weiter(ocr, rgb, b, dragonball, ocr.lies(ausschnitt(rgb, b.text, dragonball))) is None
    b.text = [410, 830, 500, 135]
    r = text_geht_weiter(ocr, rgb, b, dragonball, ocr.lies(ausschnitt(rgb, b.text, dragonball)))
    assert r is not None and len(r["text"]) > 40


# --- Abriss des TV-Kanals ---

def test_abriss_steht_im_verlauf(umgebung):
    client, dienst, tv, *_ = umgebung
    tv.melder("tv_weg", grund="antwortete nicht mehr (Netz oder WLAN)")
    tv.melder("tv_da", nach_s=7)
    v = client.get("/api/zustand").json()["verlauf"]
    assert [(e["art"], e.get("grund"), e.get("nach_s")) for e in v] == [
        ("tv_da", None, 7), ("tv_weg", "antwortete nicht mehr (Netz oder WLAN)", None)]


def test_tv_pruefen_ohne_ton(umgebung):
    client, dienst, tv, *_ = umgebung
    assert client.post("/api/tv/pruefen", json={}).json() == {"ok": True, "app": "com.webos.app.hdmi4", "eingang": True}
    assert tv.ansagen == [] and tv.screenshots == 0


def test_warum_bei_frage_und_antworten(tmp_path):
    """Zelda zeigt Frage und Antworten zugleich. Sind beide gelesen, kommt nichts mehr „gleich dran“."""
    shutil.copy(REPO / "profile" / "zelda-totk.yaml", tmp_path / "zelda-totk.yaml")
    stimme = StimmeAttrappe()

    class Ocr:
        def lies(self, rgb):
            return "Willst du das kaufen?" if rgb.shape[1] == frage_breite else "Ja, gerne"

    profil = Profilablage(tmp_path).lade("zelda-totk")
    frage_breite = next(b for b in profil.bereiche if b.auswahl is None).text[2]
    tv = TvAttrappe([jpeg("zelda-totk/20261213-231103.jpg")])
    dienst = Dienst(tv, Profilablage(tmp_path), Ocr, lambda: stimme, takt=0.01)
    dienst.lade_modelle(warten=True)
    tv.stumm = False
    with TestClient(erzeuge_app(dienst)) as client:
        client.post("/api/an", json={"id": "zelda-totk"})
        try:
            assert warte(lambda: len(stimme.texte) == 1 and tv.ansage_laeuft and tv.ansagen[-1]["eingabe_zu"])
            tv.ausgespielt()
            assert warte(lambda: stimme.texte == ["Willst du das kaufen?", "Ja, gerne"])
            assert "schon vorgelesen" in frage(client)
            dienst.sprecher.faden.join(5)  # eine gelungene Ansage löscht den Fehler am Ende
            dienst.sprecher.letzter_fehler = "RuntimeError: kaputt"
            assert "gescheitert" in frage(client)
        finally:
            dienst.vorleser.aus()
