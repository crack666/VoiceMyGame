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
