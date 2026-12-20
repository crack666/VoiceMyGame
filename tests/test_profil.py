import numpy as np
import pytest
from conftest import faelle

from vorleser.profil import (FINGERABDRUCK_SCHWELLE, Profil, Profilablage, abweichung, box_da,
                             fingerabdruck, merkmal_vorschlag, slug)


@pytest.mark.parametrize("fall", faelle(), ids=lambda f: f["bild"].split("/")[-1])
def test_merkmal_trennt_dialogboxen_vom_rest(fall, dragonball, bilder):
    """Muss 3 und 8: nur echte Dialogboxen gelten als da (20/20 wie in messungen.md 18:31)."""
    da = box_da(bilder[fall["bild"]], dragonball.bereiche[0], dragonball)
    assert da == (fall["art"] == "dialogbox")


def test_fingerabdruck_trennt_boxen(dragonball, bilder):
    b = dragonball.bereiche[0]
    a1 = fingerabdruck(bilder["dragonball/oolong_wind.jpg"], b.text, dragonball)
    a2 = fingerabdruck(bilder["dragonball/oolong_wind.jpg"], b.text, dragonball)
    c = fingerabdruck(bilder["dragonball/alter_mann_seite1.jpg"], b.text, dragonball)
    d = fingerabdruck(bilder["dragonball/alter_mann_letzte_seite.jpg"], b.text, dragonball)
    assert abweichung(a1, a2) == 0
    assert abweichung(a1, c) > FINGERABDRUCK_SCHWELLE
    assert abweichung(c, d) > FINGERABDRUCK_SCHWELLE


def test_merkmal_vorschlag_trifft_den_rahmen(dragonball, bilder):
    v = merkmal_vorschlag(bilder["dragonball/oolong_wind.jpg"], [600, 985, 800, 4], dragonball)
    assert np.abs(np.array(v["farbe"]) - [183, 98, 48]).max() < 30
    assert v["anteil_jetzt"] > 0.7
    assert 0.3 <= v["mindestanteil"] <= v["anteil_jetzt"]


def test_skaliert_auf_kleinere_bilder(dragonball, bilder):
    from PIL import Image
    klein = np.asarray(Image.fromarray(bilder["dragonball/oolong_wind.jpg"]).resize((960, 540)))
    assert box_da(klein, dragonball.bereiche[0], dragonball)


def test_speichern_behaelt_kopfkommentar(tmp_path, dragonball):
    (tmp_path / "dragonball.yaml").write_text("# Kopf bleibt\n# zweite Zeile\nname: alt\n", encoding="utf-8")
    ablage = Profilablage(tmp_path)
    ablage.speichere(dragonball)
    text = (tmp_path / "dragonball.yaml").read_text(encoding="utf-8")
    assert text.startswith("# Kopf bleibt\n# zweite Zeile\n# Gespeichert ueber die Web-Oberflaeche")
    wieder = ablage.lade("dragonball")
    assert wieder.als_dict() == dragonball.als_dict()
    ablage.speichere(wieder)  # kein zweiter Gespeichert-Vermerk
    assert (tmp_path / "dragonball.yaml").read_text(encoding="utf-8").count("Gespeichert ueber") == 1


def test_profil_ohne_merkmal_ist_ungueltig():
    with pytest.raises(ValueError):
        Profil.aus_dict("x", {"name": "X", "bereiche": [{"name": "B", "text": [0, 0, 10, 10], "merkmale": []}]})


def test_ids_sind_sicher(tmp_path):
    ablage = Profilablage(tmp_path)
    with pytest.raises(ValueError):
        ablage.lade("../geheim")
    assert slug("Zelda: Tränen des Königreichs") == "zelda-traenen-des-koenigreichs"


@pytest.mark.parametrize("name, stimme", [
    ("Yajirobi", "mann"), ("Son-Gohan", "kind"), ("Son Gohan", "kind"), ("Bulma", "frau"),
    ("Muten-Roshi", "alt"), ("Dr. Briefs", "alt"), ("Kuririn", "mann"), ("Kaioshin", "mann"),
    ("Freundlicher alter-Mann", "alt"), ("Frau mit Angst vor Bevölkerungsschwund", "frau"),
    ("Händlerin", "frau"), ("Kleiner Junge", "kind"), ("Junge Frau", "frau"),
    ("Lebhafter Schwätzer", "mann"), ("", "mann"), (None, "mann"),
])
def test_stimme_je_figur(dragonball, name, stimme):
    """Issue #18: Figur (auch mit Lesefehler), dann Muster, dann Standard."""
    from vorleser.profil import stimme_fuer
    assert stimme_fuer(dragonball, name) == stimme


def test_ohne_stimmen_entscheidet_der_dienst():
    from vorleser.profil import stimme_fuer
    p = Profil.aus_dict("x", {"bereiche": [{"name": "b", "text": [0, 0, 10, 10],
                                            "merkmale": [{"name": "m", "rechteck": [0, 0, 5, 5], "farbe": [1, 2, 3]}]}]})
    assert p.stimmen is None and stimme_fuer(p, "Bulma") is None
    assert "stimmen" not in p.als_dict()


def test_stimmen_bleiben_beim_speichern(tmp_path, dragonball):
    ablage = Profilablage(tmp_path)
    ablage.speichere(dragonball)
    wieder = ablage.lade(dragonball.id)
    assert wieder.stimmen == dragonball.stimmen


def test_kaputtes_stimmen_muster():
    with pytest.raises(ValueError, match="Muster"):
        Profil.aus_dict("x", {"bereiche": [{"name": "b", "text": [0, 0, 10, 10],
                                            "merkmale": [{"name": "m", "rechteck": [0, 0, 5, 5], "farbe": [1, 2, 3]}]}],
                              "stimmen": {"muster": {"(kaputt": "frau"}}})


@pytest.mark.parametrize("inhalt", ["name: [offen", "- nur\n- eine Liste\n",
                                    "bereiche:\n  - {name: A, text: [1, 2, 3, 4], merkmale: [{tippfehler: 1}]}\n"])
def test_kaputtes_yaml_ist_ein_wertfehler(tmp_path, inhalt):
    """Antwortlisten stehen von Hand im YAML. Ein Tippfehler muss als ValueError ankommen, den die
    Web-Oberflaeche abfaengt, statt als HTTP 500."""
    (tmp_path / "x.yaml").write_text(inhalt, encoding="utf-8")
    with pytest.raises(ValueError):
        Profilablage(tmp_path).lade("x")
    assert Profilablage(tmp_path).liste() == []


def test_gleichzeitiges_schalten_verliert_nichts(tmp_path):
    """Zwei Haken schnell nacheinander sind zwei Anfragen in zwei Faeden."""
    from concurrent.futures import ThreadPoolExecutor
    ablage = Profilablage(tmp_path)
    namen = {f"B{i}" for i in range(16)}
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: ablage.schalte("x", n, False), namen))
    assert ablage.abgeschaltet("x") == namen
