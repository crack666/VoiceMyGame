"""Fremde Webseiten und fremde Host-Namen kommen nicht an den Dienst (Tiefenprüfung 23.12.2026).
Die Oberfläche hat keine Anmeldung; ein Browser im Heimnetz darf nicht zum Boten einer fremden Seite werden."""
import asyncio

import pytest
from conftest import REPO, StimmeAttrappe, jpeg, wav
from fastapi.testclient import TestClient

from vorleser.profil import Profilablage
from vorleser.stimmablage import MAX_BYTES, Stimmablage
from vorleser.tv import TvAttrappe
from vorleser.web import Dienst, erzeuge_app


@pytest.fixture
def app(tmp_path, ocr_attrappe):
    dienst = Dienst(TvAttrappe([jpeg("dragonball/oolong_wind.jpg")]), Profilablage(REPO / "profile"),
                    lambda: ocr_attrappe, StimmeAttrappe,
                    stimmablage=Stimmablage(REPO / "stimmen", tmp_path / "eigene"))
    dienst.lade_modelle(warten=True)
    return erzeuge_app(dienst, hosts=("vorleser.example.org",))


@pytest.fixture
def client(app):
    with TestClient(app, base_url="http://192.168.0.20:8770") as c:
        yield c


@pytest.mark.parametrize("host", ["192.168.0.20:8770", "localhost:8770", "127.0.0.1", "[::1]:8770", "pc:8770",
                                  "PC.local:8770", "pc.fritz.box", "host.docker.internal:8770",
                                  "vorleser.example.org"])
def test_namen_aus_dem_heimnetz(client, host):
    assert client.get("/api/zustand", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", ["boese.example:8770", "192.168.0.20.boese.example", "fritz.box.boese.example",
                                  "local.boese.example", ""])
def test_fremder_name_bekommt_nichts(client, host):
    """DNS-Rebinding: Die fremde Seite zeigt mit ihrem Namen auf die Adresse im Heimnetz und läse
    sonst Screenshots und Protokoll mit."""
    for pfad in ("/", "/api/zustand", "/static/app.js"):
        assert client.get(pfad, headers={"Host": host}).status_code == 403


@pytest.mark.parametrize("herkunft", ["https://boese.example", "null", "http://192.168.0.20:8820", "http://[kaputt"])
def test_fremde_seite_schaltet_nichts(client, app, herkunft):
    """Diese Aufrufe schickt ein Browser ohne Rückfrage (kein Preflight), auch von einer fremden Seite."""
    kopf = {"Origin": herkunft}
    for pfad in ("/api/aus", "/api/still", "/api/screenshot"):
        assert client.post(pfad, headers=kopf).status_code == 403
    r = client.post("/api/stimmen/fremd", content=wav(5), headers={**kopf, "Content-Type": "text/plain"})
    assert r.status_code == 403
    assert "fremd" not in app.state.dienst.stimmablage.namen()


@pytest.mark.parametrize("kopf", [{}, {"Origin": "http://192.168.0.20:8770"},
                                  {"Origin": "https://vorleser.example.org"}])
def test_eigene_seite_und_skripte_duerfen(client, kopf):
    """Ohne Origin kommen curl, Home Assistant und vorleser.diagnose."""
    assert client.post("/api/aus", headers=kopf).status_code == 200


def test_zu_grosser_upload_wird_nicht_erst_ganz_gelesen(app):
    gelesen, antwort = 0, []

    async def empfange():
        nonlocal gelesen
        gelesen += 1024 * 1024
        return {"type": "http.request", "body": bytes(1024 * 1024), "more_body": gelesen < 50 * MAX_BYTES}

    async def sende(m):
        antwort.append(m)

    asyncio.run(app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
                     "scheme": "http", "path": "/api/stimmen/riesig", "raw_path": b"/api/stimmen/riesig",
                     "query_string": b"", "root_path": "", "client": ("192.168.0.21", 1),
                     "server": ("192.168.0.20", 8770), "headers": [(b"host", b"192.168.0.20:8770")]},
                    empfange, sende))
    assert antwort[0]["status"] == 413
    assert gelesen <= MAX_BYTES + 4 * 1024 * 1024
