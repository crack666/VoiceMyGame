"""Was auf der Platte liegt, geht nicht still verloren (Tiefenprüfung 23.12.2026)."""
import json
import math
import shutil
from pathlib import Path

import pytest
from conftest import REPO, StimmeAttrappe, jpeg
from fastapi.testclient import TestClient
from test_protokoll import Uhr, eintragen

from vorleser import __main__ as start
from vorleser.galerie import Galerie
from vorleser.profil import Profil, Profilablage
from vorleser.protokoll import Protokoll
from vorleser.tv import TvAttrappe
from vorleser.web import Dienst, erzeuge_app

A = "dragonball/oolong_wind.jpg"


@pytest.fixture
def ablage(tmp_path):
    shutil.copy(REPO / "profile" / "dragonball.yaml", tmp_path / "dragonball.yaml")
    return Profilablage(tmp_path)


@pytest.fixture
def client(ablage, ocr_attrappe):
    dienst = Dienst(TvAttrappe([jpeg(A)]), ablage, lambda: ocr_attrappe, StimmeAttrappe)
    dienst.lade_modelle(warten=True)
    with TestClient(erzeuge_app(dienst)) as c:
        yield c


@pytest.fixture
def platte_voll(monkeypatch):
    """Jedes write_text bricht nach der Hälfte ab, wie bei voller Platte oder einem Absturz."""
    echt = Path.write_text

    def halb(self, text, *a, **kw):
        echt(self, text[:len(text) // 2], *a, **kw)
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_text", halb)


# --- Profile ---

def test_neues_profil_ueberschreibt_kein_vorhandenes(client, ablage):
    """„+ Neues Profil“ mit dem Namen eines vorhandenen ersetzte es ohne Rückfrage, samt Kommentaren."""
    pfad = ablage.ordner / "dragonball.yaml"
    vorher = pfad.read_bytes()
    entwurf = {**ablage.lade("dragonball").als_dict(), "name": "DragonBall"}
    r = client.put("/api/profile/neu", json=entwurf)
    assert r.status_code == 409 and "gibt es schon" in r.json()["detail"]
    assert pfad.read_bytes() == vorher
    assert client.put("/api/profile/dragonball", json=entwurf).status_code == 200  # ändern geht weiter


def test_abbruch_beim_speichern_laesst_das_alte_profil_stehen(ablage, platte_voll):
    vorher = (ablage.ordner / "dragonball.yaml").read_bytes()
    with pytest.raises(OSError):
        ablage.speichere(ablage.lade("dragonball"))
    assert (ablage.ordner / "dragonball.yaml").read_bytes() == vorher
    assert [p.name for p in ablage.ordner.iterdir()] == ["dragonball.yaml"]


def test_abbruch_beim_speichern_laesst_die_alte_galerie_stehen(tmp_path, request):
    galerie = Galerie(tmp_path)
    galerie.speichere("spiel", b"\xff\xd8eins", "Dialogbox")
    vorher = galerie.liste("spiel")
    request.getfixturevalue("platte_voll")
    with pytest.raises(OSError):
        galerie.speichere("spiel", b"\xff\xd8zwei", None)
    assert galerie.liste("spiel") == vorher


@pytest.mark.parametrize("feld, wert", [("mindestanteil", None), ("toleranz", None), ("mindestanteil", math.nan),
                                        ("farbe", [1, 2, "<img>"])])
def test_merkmal_ohne_zahl_wird_abgelehnt(ablage, feld, wert):
    """Ein getipptes „0,5“ kam als null an, wurde gespeichert, und die Schleife scheiterte in jedem Takt."""
    daten = ablage.lade("dragonball").als_dict()
    daten["bereiche"][0]["merkmale"][0][feld] = wert
    with pytest.raises(ValueError, match="keine Zahl"):
        Profil.aus_dict("x", daten)


@pytest.mark.parametrize("aufloesung", [[0, 1080], [1920], ["a", "b"], [1920, None]])
def test_unbrauchbare_aufloesung_wird_abgelehnt(ablage, aufloesung):
    daten = {**ablage.lade("dragonball").als_dict(), "aufloesung": aufloesung}
    with pytest.raises(ValueError):
        Profil.aus_dict("x", daten)


# --- Zuordnungen und Schalter (JSON) ---

def test_kaputte_zuordnung_wird_beiseitegelegt(ablage):
    """Ein Tippfehler in stimmen.json: Der nächste Klick schrieb eine Datei, in der alles andere fehlte."""
    kaputt = '{"dragonball": {"figuren": {"Goku": "goku",}}}'
    (ablage.ordner / "stimmen.json").write_text(kaputt, encoding="utf-8")
    assert ablage.stimmzuordnung("dragonball")["figuren"] == {}  # Lesen fasst nichts an
    assert (ablage.ordner / "stimmen.json").exists()
    ablage.ordne_zu("dragonball", figur="Bulma", stimme="frau")
    assert ablage.stimmzuordnung("dragonball")["figuren"] == {"Bulma": "frau"}
    rest, = ablage.ordner.glob("stimmen.json.kaputt-*")
    assert rest.read_text(encoding="utf-8") == kaputt


def test_json_mit_bom_aus_dem_editor(ablage):
    daten = {"dragonball": {"figuren": {"Goku": "goku"}}}
    (ablage.ordner / "stimmen.json").write_text(json.dumps(daten), encoding="utf-8-sig")
    ablage.ordne_zu("dragonball", figur="Bulma", stimme="frau")
    assert ablage.stimmzuordnung("dragonball")["figuren"] == {"Goku": "goku", "Bulma": "frau"}


# --- Protokoll ---

def test_absturz_mitten_im_umlaut(tmp_path):
    """Die halbe Zeile endet mitten in einem „ü“: Der ganze Tag ließ sich nicht mehr lesen, und die
    nächste Ansage klebte an der halben Zeile."""
    p = Protokoll(tmp_path, jetzt=Uhr())
    eintragen(p, "Ganz.")
    with (tmp_path / "2026-12-20" / "ansagen.jsonl").open("ab") as f:
        f.write('{"id": "20261220-185900", "text": "Gemü'.encode()[:-1])
    assert [e["text"] for e in p.liste()] == ["Ganz."]
    eintragen(p, "Danach.", ton=False)
    assert [e["text"] for e in p.liste()] == ["Danach.", "Ganz."]


def test_zeilentrenner_im_text(tmp_path):
    p = Protokoll(tmp_path, jetzt=Uhr())
    eintragen(p, "Eins\u2028zwei")
    assert [e["text"] for e in p.liste()] == ["Eins\u2028zwei"]


def test_gesperrter_tag_haelt_das_aufraeumen_nicht_auf(tmp_path, monkeypatch):
    """Eine Datei, die gerade jemand abspielt, lässt sich unter Windows nicht löschen."""
    for tag in ("2026-12-01", "2026-12-02"):
        (tmp_path / tag).mkdir()
        (tmp_path / tag / "ansagen.jsonl").write_text("{}\n", encoding="utf-8")
    echt = shutil.rmtree

    def rmtree(pfad, ignore_errors=False, **kw):
        if Path(pfad).name == "2026-12-01":
            if ignore_errors:
                return
            raise PermissionError(13, "in Benutzung")
        echt(pfad, ignore_errors=ignore_errors, **kw)

    monkeypatch.setattr("vorleser.protokoll.shutil.rmtree", rmtree)
    p = Protokoll(tmp_path, jetzt=Uhr())
    p.warte()
    assert p.tagesliste() == ["2026-12-01"]


def test_leerer_protokollordner_heisst_aus(tmp_path, monkeypatch):
    """VORLESER_PROTOKOLL= schaltete nur tv.log ab; das Protokoll räumte dann im Arbeitsordner auf."""
    alt = tmp_path / "2020-01-01"
    alt.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VORLESER_PROTOKOLL", "")
    assert start.protokoll_aus_umgebung() is None
    assert alt.exists()
    monkeypatch.setenv("VORLESER_PROTOKOLL", str(tmp_path / "p"))
    assert start.protokoll_aus_umgebung().ordner == tmp_path / "p"
    monkeypatch.setenv("VORLESER_PROTOKOLL_TAGE", "0")
    assert start.protokoll_aus_umgebung() is None
