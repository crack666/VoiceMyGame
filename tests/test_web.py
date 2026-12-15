import shutil
import time

import pytest
from conftest import REPO, StimmeAttrappe, jpeg
from fastapi.testclient import TestClient

from vorleser.profil import Profilablage
from vorleser.tv import TvAttrappe
from vorleser.web import Dienst, erzeuge_app

A = "dragonball/oolong_wind.jpg"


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


def test_seite_und_zustand(umgebung):
    client, *_ = umgebung
    assert "Spiel-Vorleser" in client.get("/").text
    assert client.get("/static/app.js").headers["cache-control"] == "no-cache"  # sonst bleibt altes JS (#33)
    z = client.get("/api/zustand").json()
    assert z["aktiv"] is None and z["status"] == "aus"
    assert z["modelle"] == {"ocr": True, "stimme": True, "fehler": {}}


def test_profil_einrichten_wie_in_der_oberflaeche(umgebung):
    client, dienst, tv, stimme, ordner = umgebung
    assert client.post("/api/pruefen", json={"profil": {}}).status_code == 409  # ohne Screenshot
    r = client.post("/api/screenshot", json={}).json()
    assert (r["breite"], r["hoehe"]) == (1920, 1080)
    assert client.get("/api/screenshot.jpg").content[:2] == b"\xff\xd8"

    m = client.post("/api/merkmal", json={"rechteck": [600, 985, 800, 4], "aufloesung": [1920, 1080]}).json()
    entwurf = {"name": "Testspiel", "aufloesung": [1920, 1080],
               "bereiche": [{"name": "Dialogbox", "text": [410, 830, 1090, 135],
                             "merkmale": [{"name": "Rahmen", "rechteck": [600, 985, 800, 4], **{
                                 k: m[k] for k in ("farbe", "toleranz", "mindestanteil")}}]}]}
    p = client.post("/api/pruefen", json={"profil": entwurf}).json()["bereiche"][0]
    assert p["box_da"] and p["text"].startswith("Aber ein unglaublich starker Wind")

    gespeichert = client.put("/api/profile/neu", json=entwurf).json()
    assert gespeichert["id"] == "testspiel" and (ordner / "testspiel.yaml").exists()
    assert {x["id"] for x in client.get("/api/profile").json()} == {"dragonball", "testspiel"}

    assert client.post("/api/probe", json={"text": p["text"]}).json() == {"ok": True}
    dienst.sprecher.faden.join(5)
    assert stimme.texte == [p["text"]] and tv.ansagen[-1]["bytes"] > 0


def test_an_und_aus(umgebung):
    client, dienst, tv, stimme, _ = umgebung
    assert client.post("/api/an", json={"id": "gibtsnicht"}).status_code == 404
    assert client.post("/api/an", json={"id": "dragonball"}).json()["aktiv"]["id"] == "dragonball"
    ende = time.monotonic() + 5
    while not stimme.texte and time.monotonic() < ende:
        time.sleep(0.02)
    z = client.get("/api/zustand").json()
    assert z["aktiv"]["name"] == "Dragon Ball"
    assert any(e["art"] == "vorgelesen" for e in z["verlauf"])
    assert [p["aktiv"] for p in client.get("/api/profile").json()] == [True]
    client.post("/api/aus", json={})
    z = client.get("/api/zustand").json()
    assert z["aktiv"] is None and z["verlauf"][0]["art"] == "aus"


def test_ungueltiges_profil_wird_abgelehnt(umgebung):
    client, *_ = umgebung
    r = client.put("/api/profile/neu", json={"name": "Kaputt", "bereiche": [{"name": "B", "text": [0, 0, 5, 5],
                                                                           "merkmale": []}]})
    assert r.status_code == 422
