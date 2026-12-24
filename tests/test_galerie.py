"""Galerie je Spiel und Ausschluss-Merkmale (Issues #22, #23)."""
import copy
import hashlib
import shutil
from pathlib import Path

import numpy as np
import pytest
import yaml
from conftest import REPO, StimmeAttrappe, jpeg
from fastapi.testclient import TestClient

from vorleser.ablauf import Sprecher, Vorleser, jpeg_zu_rgb
from vorleser.galerie import Galerie, galerie_pruefen
from vorleser.profil import Merkmal, Profil, Profilablage, ausschnitt, box_da, merkmale_pruefen
from vorleser.tv import TvAttrappe
from vorleser.web import Dienst, erzeuge_app

TESTDATEN = REPO / "testdaten"
A = "dragonball/oolong_wind.jpg"


def _galerien() -> list[tuple[str, dict]]:
    """Alle Eintraege aus testdaten/<profil>/galerie.yaml, zu denen es ein Profil gibt."""
    faelle = []
    for datei in sorted(TESTDATEN.glob("*/galerie.yaml")):
        pid = datei.parent.name
        if not (REPO / "profile" / f"{pid}.yaml").exists():
            continue
        faelle += [(pid, e) for e in yaml.safe_load(datei.read_text(encoding="utf-8")) or []]
    return faelle


@pytest.mark.parametrize("pid,eintrag", _galerien(), ids=lambda x: x if isinstance(x, str) else x["bild"])
def test_profil_ordnet_seine_galerie_richtig_ein(pid, eintrag):
    """Was jemand in der Oberflaeche als Box oder keine Box abgelegt hat, muss das Profil so sehen."""
    profil = Profilablage(REPO / "profile").lade(pid)
    galerie = Galerie(TESTDATEN)
    e = galerie_pruefen(profil, [eintrag], lambda b: jpeg_zu_rgb(galerie.bildpfad(pid, b).read_bytes()))[0]
    assert e["richtig"], f"{eintrag} -> {e['bereiche']}"


# --- Ausschluss-Merkmal ---

def _mit_ausschluss(dragonball, mindestanteil=None) -> Profil:
    """Dragon Ball mit einem Ausschluss genau auf dem Rahmen: Wo die Box ist, schliesst er sie aus."""
    p = copy.deepcopy(dragonball)
    rahmen = p.bereiche[0].merkmale[0]
    p.bereiche[0].merkmale.append(Merkmal(name="Rahmen verboten", rechteck=list(rahmen.rechteck),
                                          farbe=list(rahmen.farbe),
                                          mindestanteil=mindestanteil or rahmen.mindestanteil,
                                          ausschluss=True))
    return p


def test_ausschluss_verhindert_die_box(dragonball, bilder):
    rgb = bilder[A]
    assert box_da(rgb, dragonball.bereiche[0], dragonball)
    p = _mit_ausschluss(dragonball)
    ergebnis = merkmale_pruefen(rgb, p.bereiche[0], p)
    assert ergebnis[-1]["ausschluss"] and not ergebnis[-1]["ok"]
    assert not box_da(rgb, p.bereiche[0], p)
    # Erst ab dem Mindestanteil schliesst er aus: unerreichbar hoch = Box wieder da
    p = _mit_ausschluss(dragonball, mindestanteil=1.01)
    assert box_da(rgb, p.bereiche[0], p)


def test_ausschluss_bleibt_beim_speichern(tmp_path, dragonball):
    ablage = Profilablage(tmp_path)
    p = _mit_ausschluss(dragonball)
    ablage.speichere(p)
    text = (tmp_path / "dragonball.yaml").read_text(encoding="utf-8")
    assert text.count("ausschluss") == 1  # nur am Ausschluss, nicht an jedem Merkmal
    assert ablage.lade("dragonball").bereiche[0].merkmale[-1].ausschluss


def test_nur_ausschluss_ist_kein_profil():
    with pytest.raises(ValueError, match="kein Ausschluss"):
        Profil.aus_dict("x", {"bereiche": [{"name": "B", "text": [0, 0, 10, 10], "merkmale": [
            {"name": "M", "rechteck": [0, 0, 5, 5], "farbe": [0, 0, 0], "ausschluss": True}]}]})


# --- Galerie ---

def test_galerie_ablage(tmp_path):
    g = Galerie(tmp_path)
    assert g.liste("spiel") == []
    a = g.speichere("spiel", jpeg(A), "Dialogbox")
    b = g.speichere("spiel", jpeg(A), None, notiz="Inventar")
    assert a["bild"] != b["bild"]  # gleiche Sekunde: zweiter Name bekommt -2
    assert [e["erwartet"] for e in g.liste("spiel")] == ["Dialogbox", None]
    assert g.liste("spiel")[1]["notiz"] == "Inventar"
    assert g.aendere("spiel", b["bild"], "Dialogbox")["erwartet"] == "Dialogbox"
    assert g.vorschau("spiel", a["bild"])[:2] == b"\xff\xd8"
    g.loesche("spiel", a["bild"])
    assert [e["bild"] for e in g.liste("spiel")] == [b["bild"]]
    assert not (tmp_path / "spiel" / a["bild"]).exists()
    assert (tmp_path / "spiel" / "galerie.yaml").read_text(encoding="utf-8").startswith("# Galerie")


@pytest.mark.parametrize("pid,bild", [("../profile", "20261213-224955.jpg"), ("spiel", "../galerie.yaml"),
                                      ("spiel", "galerie.yaml"), ("Spiel", "20261213-224955.jpg")])
def test_galerie_nimmt_keine_fremden_pfade(tmp_path, pid, bild):
    with pytest.raises(ValueError):
        Galerie(tmp_path).bildpfad(pid, bild)


def test_erwarteter_bereich_fehlt_im_profil(dragonball, bilder):
    e = galerie_pruefen(dragonball, [{"bild": A, "erwartet": "Untertitel"}], lambda b: bilder[b])[0]
    assert not e["richtig"]


def test_galerie_ueber_die_oberflaeche(tmp_path, ocr_attrappe):
    profile = tmp_path / "profile"
    profile.mkdir()
    shutil.copy(REPO / "profile" / "dragonball.yaml", profile / "dragonball.yaml")
    tv = TvAttrappe([jpeg(A)])
    dienst = Dienst(tv, Profilablage(profile), lambda: ocr_attrappe, lambda: StimmeAttrappe(), takt=0.01,
                    galerie=Galerie(tmp_path / "testdaten"))
    dienst.lade_modelle(warten=True)
    with TestClient(erzeuge_app(dienst)) as client:
        assert client.post("/api/galerie/dragonball", json={"erwartet": None}).status_code == 409
        client.post("/api/screenshot", json={})
        box = client.post("/api/galerie/dragonball", json={"erwartet": "Dialogbox"}).json()["eintrag"]
        falsch = client.post("/api/galerie/dragonball", json={"erwartet": None}).json()["eintrag"]
        assert len(client.get("/api/galerie/dragonball").json()["eintraege"]) == 2
        assert client.get(f"/api/galerie/dragonball/{box['bild']}?klein=1").content[:2] == b"\xff\xd8"

        profil = client.get("/api/profile/dragonball").json()
        r = client.post("/api/galerie/dragonball/pruefen", json={"profil": profil}).json()
        assert r["falsch"] == 1  # dasselbe Bild als "keine Box" abgelegt
        assert [x["richtig"] for x in r["bilder"]] == [True, False]

        assert client.put(f"/api/galerie/dragonball/{falsch['bild']}", json={"erwartet": "Dialogbox"}).status_code == 200
        assert client.post("/api/galerie/dragonball/pruefen", json={"profil": profil}).json()["falsch"] == 0

        assert client.post(f"/api/galerie/dragonball/{box['bild']}/laden", json={}).json()["breite"] == 1920
        assert client.delete(f"/api/galerie/dragonball/{box['bild']}").status_code == 200
        assert client.delete(f"/api/galerie/dragonball/{box['bild']}").status_code == 404
        assert client.get("/api/galerie/..%2Fprofile").status_code in (404, 422)
    dienst.vorleser.aus()
    assert Path(tmp_path / "testdaten" / "dragonball" / falsch["bild"]).exists()


# --- Getippter Text (Zelda, Issue #22) ---

GETIPPT = ["20261213-225238.jpg", "20261213-225239.jpg", "20261213-225240.jpg", "20261213-225241.jpg",
           "20261213-225304.jpg", "20261213-225305.jpg", "20261213-225306.jpg"]
TEXTE = {"20261213-225239.jpg": "Dein Erscheinungsbild... Nun, sagen wir ei",
         "20261213-225240.jpg": "Dein Erscheinungsbild... Nun, sagen wir einmal, ihm fehlt noch das gewisse Etwas.",
         "20261213-225241.jpg": "Dein Erscheinungsbild... Nun, sagen wir einmal, ihm fehlt noch das gewisse Etwas.",
         "20261213-225304.jpg": "Ah, Verzeihung. Als Erstes fäll",
         "20261213-225305.jpg": "Ah, Verzeihung. Als Erstes fällt mein Blick immer auf die Kleidung, die jemand trägt.",
         "20261213-225306.jpg": "Ah, Verzeihung. Als Erstes fällt mein Blick immer auf die Kleidung, die jemand trägt."}


class ZeldaOcr:
    """Text je Mitschnitt-Bild, wie ihn die echte OCR am 13.12.2026 las (gekuerzt)."""

    def __init__(self, profil, bilder):
        self._h = lambda rgb: hashlib.sha1(rgb.tobytes()).hexdigest()
        b = profil.bereiche[0]
        self.texte = {}
        for name, rgb in bilder.items():
            self.texte[self._h(ausschnitt(rgb, b.text, profil).copy())] = TEXTE.get(name, "")
            self.texte[self._h(ausschnitt(rgb, b.sprecher, profil).copy())] = "Nobo"

    def lies(self, rgb):
        return self.texte.get(self._h(rgb.copy()), "")


@pytest.mark.parametrize("stabil,erwartet", [
    (2, [TEXTE["20261213-225240.jpg"], TEXTE["20261213-225305.jpg"]]),
    (1, [TEXTE["20261213-225239.jpg"], TEXTE["20261213-225240.jpg"],
         TEXTE["20261213-225305.jpg"]]),
])
def test_getippter_text_wird_einmal_gelesen(stabil, erwartet):
    """Mit stabil_bilder 2 liest der Vorleser erst den fertigen Text; mit 1 den halben nur
    noch einmal: Dann hat er gemerkt, dass getippt wird, und wartet (24.12.2026, vorher jedes Mal)."""
    profil = copy.deepcopy(Profilablage(REPO / "profile").lade("zelda-totk"))
    profil.bereiche[0].stabil_bilder = stabil
    g = Galerie(TESTDATEN)
    bilder = {n: jpeg_zu_rgb(g.bildpfad("zelda-totk", n).read_bytes()) for n in GETIPPT}
    tv, stimme = TvAttrappe(), StimmeAttrappe()
    sprecher = Sprecher(tv, lambda: stimme)
    ocr = ZeldaOcr(profil, bilder)
    v = Vorleser(tv, lambda: ocr, sprecher)
    v.profil = profil
    for n in GETIPPT:
        v.schritt(bilder[n])
        if sprecher.faden:
            sprecher.faden.join(5)
    assert stimme.texte == erwartet


# --- Kanten-Merkmal (halb durchsichtige Boxen, Issue #22) ---

def test_kante_speichern_und_pruefen(tmp_path):
    profil = Profilablage(REPO / "profile").lade("zelda-totk")
    ablage = Profilablage(tmp_path)
    ablage.speichere(profil)
    d = yaml.safe_load((tmp_path / "zelda-totk.yaml").read_text(encoding="utf-8"))
    oben = d["bereiche"][0]["merkmale"][0]
    assert oben["art"] == "kante" and "farbe" not in oben and "toleranz" not in oben
    assert "art" not in d["bereiche"][0]["merkmale"][2]  # Farbmerkmal bleibt so kurz wie bisher
    assert ablage.lade("zelda-totk").bereiche[0].merkmale == profil.bereiche[0].merkmale
    with pytest.raises(ValueError, match="dunkel"):
        oben["dunkel"] = "links"
        Profil.aus_dict("x", d)


def test_kante_vorschlag_am_dialog():
    from vorleser.profil import kante_vorschlag
    rgb = jpeg_zu_rgb((TESTDATEN / "zelda-totk" / "20261213-230043.jpg").read_bytes())
    profil = Profil(id="x", name="x", aufloesung=[1920, 1080])
    v = kante_vorschlag(rgb, [600, 976, 720, 22], profil)  # Unterkante: innen ist oben
    assert v["dunkel"] == "oben" and v["verhaeltnis"] < 0.5 and v["anteil_jetzt"] > 0.9
    schwarz = rgb * 0
    assert kante_vorschlag(schwarz, [600, 788, 720, 22], profil)["anteil_jetzt"] == 0  # Schwarz ist keine Kante


# --- Antwortliste: nur der gewaehlte Eintrag (Zelda, Issue #25) ---

FRAGE = "Ein normales Bett kostet 20 Rubine. Ein Mahlon-Bett 50 Rubine."
ANTWORTEN = {"20261213-230958.jpg": "Verkaufen!", "20261213-231047.jpg": "Kaufen!",
             "20261213-231052.jpg": "Lass mal gut sein.", "20261213-231103.jpg": "Normales Bett.",
             "20261213-231138.jpg": "Lieber doch nicht."}


@pytest.mark.parametrize("bild,oben", [("20261213-230958.jpg", 789), ("20261213-231047.jpg", 711),
                                       ("20261213-231052.jpg", 867), ("20261213-231103.jpg", 633),
                                       ("20261213-231138.jpg", 867)])
def test_gewaehlter_eintrag_wird_gefunden(bild, oben):
    from vorleser.profil import auswahl_finden
    profil = Profilablage(REPO / "profile").lade("zelda-totk")
    rgb = jpeg_zu_rgb((TESTDATEN / "zelda-totk" / bild).read_bytes())
    r = auswahl_finden(rgb, profil.bereiche[1], profil)
    assert r is not None and abs(r[1] - oben) <= 2 and 50 <= r[3] <= 62


def test_antwort_wartet_auf_die_frage():
    """Die Frage zuerst und ungekuerzt, dann der gewaehlte Eintrag, dann jeder neue einmal."""
    from vorleser.profil import auswahl_finden
    profil = Profilablage(REPO / "profile").lade("zelda-totk")
    dialog, antworten = profil.bereiche
    g = Galerie(TESTDATEN)
    namen = ["20261213-231101.jpg", "20261213-231103.jpg", "20261213-231103.jpg", "20261213-231103.jpg",
             "20261213-231103.jpg", "20261213-231138.jpg", "20261213-231138.jpg"]
    bilder = {n: jpeg_zu_rgb(g.bildpfad("zelda-totk", n).read_bytes()) for n in set(namen)}
    h = lambda rgb: hashlib.sha1(np.ascontiguousarray(rgb).tobytes()).hexdigest()  # noqa: E731
    texte = {}
    for n, rgb in bilder.items():
        texte[h(ausschnitt(rgb, dialog.text, profil))] = FRAGE if n != "20261213-231101.jpg" else "Willkommen"
        r = auswahl_finden(rgb, antworten, profil)
        if r:
            texte[h(ausschnitt(rgb, r, profil))] = ANTWORTEN[n]

    class Ocr:
        def lies(self, rgb):
            return texte.get(h(rgb), "")

    tv, stimme = TvAttrappe(), StimmeAttrappe()
    sprecher = Sprecher(tv, lambda: stimme)
    ocr = Ocr()
    v = Vorleser(tv, lambda: ocr, sprecher)
    v.profil = profil
    gesagt = []
    for i, n in enumerate(namen):
        v.schritt(bilder[n])
        if sprecher.faden:
            sprecher.faden.join(5)
        gesagt.append(list(stimme.texte))
        if i == 3:
            tv.ausgespielt()  # die Frage ist erst nach dem vierten Bild zu Ende
    assert gesagt[2] == [FRAGE]          # Frage steht zwei Bilder: gelesen; Antwort wartet
    assert gesagt[3] == [FRAGE]          # Frage laeuft noch: Antwort wartet weiter
    assert gesagt[4] == [FRAGE, "Normales Bett."]  # Frage zu Ende: jetzt der gewaehlte Eintrag
    assert stimme.texte == [FRAGE, "Normales Bett.", "Lieber doch nicht."]
    assert not any(a["abgebrochen"] for a in tv.ansagen[:1])  # die Frage wurde nicht abgeschnitten


def test_auswahl_im_profil():
    d = {"bereiche": [{"name": "A", "text": [0, 0, 10, 100], "merkmale": [],
                       "auswahl": {"spalte": [0, 0, 5, 100], "hoehe": 20}}]}
    p = Profil.aus_dict("x", d)
    assert p.bereiche[0].auswahl.hoehe == 20
    assert Profil.aus_dict("x", p.als_dict()).bereiche[0].auswahl == p.bereiche[0].auswahl
    d["bereiche"][0]["auswahl"]["hoehe"] = 3
    with pytest.raises(ValueError, match="hoehe"):
        Profil.aus_dict("x", d)


def test_antworten_abschaltbar(tmp_path, ocr_attrappe):
    """Der Mensch will die Antworten abschalten koennen, falls es nervt (#25)."""
    profile = tmp_path / "profile"
    profile.mkdir()
    shutil.copy(REPO / "profile" / "zelda-totk.yaml", profile / "zelda-totk.yaml")
    bild = (TESTDATEN / "zelda-totk" / "20261213-231103.jpg").read_bytes()
    dienst = Dienst(TvAttrappe([bild]), Profilablage(profile), lambda: ocr_attrappe, lambda: StimmeAttrappe(),
                    takt=0.01)
    dienst.lade_modelle(warten=True)
    with TestClient(erzeuge_app(dienst)) as client:
        client.post("/api/an", json={"id": "zelda-totk"})
        bereiche = lambda: client.get("/api/zustand").json()["aktiv"]["bereiche"]  # noqa: E731
        assert bereiche() == [{"name": "Dialogbox", "an": True}, {"name": "Antworten", "an": True}]
        r = client.post("/api/bereich", json={"id": "zelda-totk", "bereich": "Antworten", "an": False})
        assert r.json()["abgeschaltet"] == ["Antworten"]
        assert bereiche()[1] == {"name": "Antworten", "an": False}
        # bleibt ueber erneutes Einschalten und Speichern des Profils hinweg
        client.post("/api/an", json={"id": "zelda-totk"})
        assert dienst.vorleser.abgeschaltet == {"Antworten"}
        client.put("/api/profile/zelda-totk", json=client.get("/api/profile/zelda-totk").json())
        assert dienst.vorleser.abgeschaltet == {"Antworten"}
        assert client.post("/api/bereich", json={"id": "zelda-totk", "bereich": "Gibtsnicht", "an": False}).status_code == 404
        client.post("/api/bereich", json={"id": "zelda-totk", "bereich": "Antworten", "an": True})
        assert dienst.vorleser.abgeschaltet == set()
        assert yaml.safe_load((profile / "schalter.json").read_text(encoding="utf-8")) == {}
    dienst.vorleser.aus()


def test_abgeschaltete_antworten_schweigen():
    profil = Profilablage(REPO / "profile").lade("zelda-totk")
    g = Galerie(TESTDATEN)
    rgb = jpeg_zu_rgb(g.bildpfad("zelda-totk", "20261213-231103.jpg").read_bytes())

    class Ocr:
        def lies(self, ausschnitt_rgb):
            return "Normales Bett." if ausschnitt_rgb.shape[0] < 100 else FRAGE

    tv, stimme = TvAttrappe(), StimmeAttrappe()
    sprecher = Sprecher(tv, lambda: stimme)
    ocr = Ocr()
    v = Vorleser(tv, lambda: ocr, sprecher)
    v.profil, v.abgeschaltet = profil, {"Antworten"}
    for _ in range(4):
        v.schritt(rgb)
        if sprecher.faden:
            sprecher.faden.join(5)
        tv.ausgespielt()
    assert stimme.texte == [FRAGE]


def test_tv_ziel_aus_env_datei(tmp_path, monkeypatch):
    """Die TV-Adresse steht nicht mehr im Code, sondern in .env (Issue #27)."""
    from vorleser.__main__ import aus_env_datei
    datei = tmp_path / ".env"
    datei.write_text("# Kommentar\nVORLESER_TON=aus\nVORLESER_TV=root@10.0.0.7  # Wohnzimmer\n", encoding="utf-8")
    monkeypatch.delenv("VORLESER_TV", raising=False)
    assert aus_env_datei("VORLESER_TV", datei) == "root@10.0.0.7"
    assert aus_env_datei("VORLESER_FEHLT", datei) is None
    assert aus_env_datei("VORLESER_TV", tmp_path / "gibtsnicht") is None
    monkeypatch.setenv("VORLESER_TV", "root@tv")
    assert aus_env_datei("VORLESER_TV", datei) == "root@tv"
