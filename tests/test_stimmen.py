"""Stimmen je Figur in der Web-Oberflaeche (Issue #33): Ablage, Zuordnung, gehoerte Figuren, Endpunkte.
Kein Test spricht am TV; Proben laufen ueber die StimmeAttrappe."""
import io
import shutil
import time
import wave

import pytest
from conftest import REPO, StimmeAttrappe, jpeg, wav
from fastapi.testclient import TestClient

from vorleser.profil import Profilablage, mit_zuordnung, stimme_fuer
from vorleser.stimmablage import Stimmablage, StimmFehler
from vorleser.tv import TvAttrappe
from vorleser.web import Dienst, erzeuge_app

A = "dragonball/oolong_wind.jpg"


@pytest.fixture
def ablage(tmp_path):
    grund = tmp_path / "stimmen"
    grund.mkdir()
    for name in ("mann", "frau"):
        (grund / f"{name}.wav").write_bytes(wav(8.5))
    return Stimmablage(grund, tmp_path / "eigene-stimmen")


# --- Ablage der Dateien ---

def test_eigene_stimme_ablegen_und_loeschen(ablage):
    info = ablage.speichere("goku", wav(9.2, rate=44100, kanaele=2))
    assert info == {"name": "goku", "herkunft": "eigen", "sekunden": 9.2}
    assert ablage.liste() == [
        {"name": "frau", "herkunft": "grund", "sekunden": 8.5},
        {"name": "mann", "herkunft": "grund", "sekunden": 8.5},
        {"name": "goku", "herkunft": "eigen", "sekunden": 9.2},
    ]
    assert ablage.pfad("goku") == ablage.eigene / "goku.wav"
    ablage.loesche("goku")
    assert "goku" not in ablage.namen()


@pytest.mark.parametrize("name, daten, fehler", [
    ("Goku!", wav(8), "Name"),
    ("mann", wav(8), "Grundstimme"),
    ("goku", b"ID3\x04mp3-daten", "keine lesbare WAV"),
    ("goku", wav(8, breite=1), "16 bit"),
    ("goku", wav(1.0), "1.0 s"),
    ("goku", wav(31), "31.0 s"),
    # Feste IDs: pytest vor 9.2 baut sie sonst aus den WAV-Bytes, und PYTEST_CURRENT_TEST sprengt
    # unter Windows die Laenge einer Umgebungsvariablen (32.767 Zeichen).
], ids=["name", "grundstimme", "mp3", "8-bit", "zu-kurz", "zu-lang"])
def test_ungueltige_proben(ablage, name, daten, fehler):
    with pytest.raises(StimmFehler, match=fehler):
        ablage.speichere(name, daten)
    assert not (ablage.eigene / f"{name}.wav").exists()


def test_grundstimme_bleibt(ablage):
    with pytest.raises(StimmFehler, match="Grundstimme"):
        ablage.loesche("mann")


def test_kaputte_probe_ersetzt_die_alte_nicht(ablage):
    """Pocket liest die neue Datei, bevor sie die alte ersetzt."""
    ablage.speichere("goku", wav(8))
    alt = (ablage.eigene / "goku.wav").read_bytes()

    def laden(pfad):
        assert pfad.suffix == ".wav" and pfad.name.startswith(".")  # Pocket liest .wav ohne soundfile
        raise RuntimeError("Probe unlesbar")

    with pytest.raises(StimmFehler, match="nicht bauen"):
        ablage.speichere("goku", wav(12), laden)
    assert (ablage.eigene / "goku.wav").read_bytes() == alt
    assert [p.name for p in ablage.eigene.iterdir()] == ["goku.wav"]


# --- Zuordnung ueber dem YAML ---

def test_zuordnung_gewinnt_gegen_das_profil(tmp_path, dragonball):
    shutil.copy(REPO / "profile" / "dragonball.yaml", tmp_path / "dragonball.yaml")
    profile = Profilablage(tmp_path)
    assert stimme_fuer(dragonball, "Bulma") == "frau"
    profile.ordne_zu("dragonball", figur="bulma", stimme="goku")  # anders geschrieben als im YAML
    profile.ordne_zu("dragonball", standard=True, stimme="alt")
    p = profile.lade_zum_lesen("dragonball")
    assert stimme_fuer(p, "Bulma") == "goku"
    assert stimme_fuer(p, "Oolong") == "alt"              # Standard aus der Oberflaeche
    assert stimme_fuer(p, "Chichi") == "frau"             # der Rest des YAML gilt weiter
    assert stimme_fuer(p, "Freundlicher alter Mann") == "alt"  # Muster bleiben
    # Das YAML selbst bleibt unberuehrt, samt Kommentaren
    assert (tmp_path / "dragonball.yaml").read_bytes() == (REPO / "profile" / "dragonball.yaml").read_bytes()
    profile.ordne_zu("dragonball", figur="Bulma", stimme=None)
    assert stimme_fuer(profile.lade_zum_lesen("dragonball"), "Bulma") == "frau"


def test_geloeschte_stimme_verschwindet_aus_der_zuordnung(tmp_path):
    profile = Profilablage(tmp_path)
    (tmp_path / "spiel.yaml").write_text((REPO / "profile" / "dragonball.yaml").read_text(encoding="utf-8"),
                                         encoding="utf-8")
    profile.ordne_zu("spiel", figur="Goku", stimme="goku")
    profile.ordne_zu("spiel", figur="Vegeta", stimme="mann")
    profile.ordne_zu("spiel", standard=True, stimme="goku")
    profile.stimme_entfernt("goku")
    assert profile.stimmzuordnung("spiel") == {"standard": None, "figuren": {"Vegeta": "mann"}}


def test_ohne_zuordnung_bleibt_das_profil(dragonball):
    assert mit_zuordnung(dragonball, {"standard": None, "figuren": {}}) is dragonball


def test_gehoerte_figuren_zaehlen(tmp_path):
    profile = Profilablage(tmp_path)
    for name in ["Oolong", "alter Mann", "alter-Mann", "Oolong", "Oolong", "  "]:
        profile.merke_figur("dragonball", name)
    gehoert = profile.gehoerte_figuren("dragonball")
    assert [(e["name"], e["anzahl"]) for e in gehoert] == [("Oolong", 3), ("alter-Mann", 2)]


# --- Vorleser und Endpunkte ---

@pytest.fixture
def umgebung(tmp_path, ocr_attrappe, ablage):
    shutil.copy(REPO / "profile" / "dragonball.yaml", tmp_path / "dragonball.yaml")
    tv = TvAttrappe([jpeg(A)])
    stimme = StimmeAttrappe()
    dienst = Dienst(tv, Profilablage(tmp_path), lambda: ocr_attrappe, lambda: stimme, takt=0.01,
                    stimmablage=ablage)
    dienst.lade_modelle(warten=True)
    with TestClient(erzeuge_app(dienst)) as client:
        yield client, dienst, tv, stimme
    dienst.vorleser.aus()


def test_vorleser_merkt_sich_die_figur(umgebung, dragonball, bilder):
    _, dienst, _, stimme = umgebung
    dienst.vorleser.profil = dragonball
    dienst.vorleser.schritt(bilder[A])
    dienst.sprecher.faden.join(5)
    assert [e["name"] for e in dienst.ablage.gehoerte_figuren("dragonball")] == ["Oolong"]


def test_hochladen_zuordnen_anhoeren_loeschen(umgebung):
    client, dienst, tv, stimme = umgebung
    assert client.post("/api/an", json={"id": "dragonball"}).status_code == 200

    r = client.post("/api/stimmen/oolong", content=wav(9), headers={"Content-Type": "audio/wav"})
    assert r.status_code == 200, r.text
    assert stimme.geladen[0][0] == "oolong"
    liste = client.get("/api/stimmen").json()["stimmen"]
    assert {"name": "oolong", "herkunft": "eigen", "sekunden": 9.0, "geladen": True} in liste

    z = client.post("/api/zuordnung/dragonball", json={"figur": "Oolong", "stimme": "oolong"}).json()
    zeile = next(f for f in z["figuren"] if f["name"] == "Oolong")
    assert (zeile["eigen"], zeile["stimme"], zeile["grund"]) == ("oolong", "oolong", "eigen")
    # wirkt sofort im laufenden Vorleser, ohne neu anzufangen
    assert stimme_fuer(dienst.vorleser.profil, "Oolong") == "oolong"
    assert dienst.vorleser.status != "aus"

    ende = time.monotonic() + 5  # der laufende Vorleser liest die Oolong-Box im Testbild, einmal
    while not tv.ansagen and time.monotonic() < ende:
        time.sleep(0.02)
    ansagen_vorher = len(tv.ansagen)
    probe = client.get("/api/stimmen/oolong/probe.wav", params={"text": "Hallo"})
    assert probe.status_code == 200 and probe.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(probe.content)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getnframes()) == (24000, 1, 7200)
    assert len(tv.ansagen) == ansagen_vorher and stimme.texte[-1] == "Hallo"  # Probe nur im Browser

    assert client.delete("/api/stimmen/oolong").status_code == 200
    assert "oolong" not in stimme.namen
    assert stimme_fuer(dienst.vorleser.profil, "Oolong") == "mann"  # zurueck zum Profil-Standard
    z = client.get("/api/zuordnung/dragonball").json()
    assert next(f for f in z["figuren"] if f["name"] == "Oolong")["eigen"] is None


def test_zuordnung_zeigt_herkunft(umgebung):
    client, *_ = umgebung
    z = client.get("/api/zuordnung/dragonball").json()
    zeilen = {f["name"]: f for f in z["figuren"]}
    assert (zeilen["Bulma"]["stimme"], zeilen["Bulma"]["grund"]) == ("frau", "figur")
    assert z["standard"] == "mann" and z["standard_eigen"] is None
    assert any(m["stimme"] == "kind" for m in z["muster"])
    r = client.post("/api/zuordnung/dragonball", json={"standard": True, "stimme": "frau"}).json()
    assert (r["standard"], r["standard_eigen"], r["standard_profil"]) == ("frau", "frau", "mann")


def test_fehler_der_endpunkte(umgebung):
    client, *_ = umgebung
    assert client.post("/api/zuordnung/dragonball", json={"figur": "Goku", "stimme": "gibtsnicht"}).status_code == 422
    assert client.post("/api/zuordnung/gibtsnicht", json={"figur": "Goku", "stimme": "mann"}).status_code == 404
    assert client.post("/api/stimmen/goku", content=b"kein wav").status_code == 422
    assert client.post("/api/stimmen/kaputt", content=wav(8, anhang=b"kaputt")).status_code == 422
    assert client.delete("/api/stimmen/mann").status_code == 422
    assert client.get("/api/stimmen/gibtsnicht/probe.wav").status_code == 404


def test_zuordnung_erfindet_keine_standardstimme(dragonball):
    """Ohne stimmen: im Profil gilt die Standardstimme des Dienstes (VORLESER_STANDARDSTIMME), auch
    nachdem eine einzelne Figur zugeordnet wurde."""
    from dataclasses import replace
    p = mit_zuordnung(replace(dragonball, stimmen=None), {"figuren": {"Bulma": "frau"}})
    assert stimme_fuer(p, "Bulma") == "frau"
    assert stimme_fuer(p, "Krillin") is None
    assert stimme_fuer(p, None) is None
