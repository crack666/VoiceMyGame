"""Diagnose-Werkzeug (#16): am Fall aus #14 pruefen, dass es die gewanderte Linie findet."""
import copy
import shutil

import yaml

from vorleser.diagnose import main
from vorleser.profil import Merkmal, box_da, merkmal_suchen

ALT_UNTEN = Merkmal(name="Rahmen unten", rechteck=[600, 985, 800, 4], farbe=[183, 98, 48],
                    toleranz=40, mindestanteil=0.5)


def test_merkmal_suchen_findet_die_gewanderte_linie(dragonball, bilder):
    fund = merkmal_suchen(bilder["dragonball/yajirobi_einzeilig.jpg"], ALT_UNTEN, dragonball)
    assert fund["zeilen"][0] >= 978 and fund["zeilen"][-1] <= 986
    x, y, w, h = fund["vorschlag"]["rechteck"]
    assert (x, w) == (600, 800)
    assert y <= 976 and y + h >= 989          # alte und neue Lage abgedeckt
    v = fund["vorschlag"]
    assert v["anteil_jetzt"] >= v["mindestanteil"] >= 0.1


def test_vorschlag_haelt_auf_allen_testbildern(dragonball, bilder):
    """Mit dem vorgeschlagenen Rechteck trennt das Profil weiter alle Faelle richtig."""
    from conftest import faelle
    fund = merkmal_suchen(bilder["dragonball/yajirobi_einzeilig.jpg"], ALT_UNTEN, dragonball)
    profil = copy.deepcopy(dragonball)
    unten = profil.bereiche[0].merkmale[1]
    unten.rechteck = fund["vorschlag"]["rechteck"]
    unten.mindestanteil = fund["vorschlag"]["mindestanteil"]
    for fall in faelle():
        assert box_da(bilder[fall["bild"]], profil.bereiche[0], profil) == (fall["art"] == "dialogbox"), fall["bild"]


def test_merkmal_suchen_ohne_box(dragonball, bilder):
    fund = merkmal_suchen(bilder["dragonball/kampf_anzeige.jpg"], ALT_UNTEN, dragonball)
    assert fund == {"zeilen": [], "vorschlag": None}


def test_diagnose_mit_altem_profil(tmp_path, capsys):
    """Ganzer Lauf ohne Dienst und ohne OCR: Exit 1, Vorschlag, markiertes Bild."""
    from pathlib import Path
    repo = Path(__file__).resolve().parent.parent
    daten = yaml.safe_load((repo / "profile" / "dragonball.yaml").read_text(encoding="utf-8"))
    daten["bereiche"][0]["merkmale"][1].update(rechteck=[600, 985, 800, 4], mindestanteil=0.5)
    (tmp_path / "profile").mkdir()
    (tmp_path / "profile" / "dragonball.yaml").write_text(yaml.safe_dump(daten, allow_unicode=True), encoding="utf-8")
    bild = tmp_path / "box.jpg"
    shutil.copy(repo / "testdaten" / "dragonball" / "yajirobi_einzeilig.jpg", bild)
    code = main(["--bild", str(bild), "--profile", str(tmp_path / "profile"),
                 "--ausgabe", str(tmp_path / "aus"), "--kein-ocr"])
    aus = capsys.readouterr().out
    assert code == 1
    assert "NICHT erkannt" in aus and "FAELLT DURCH" in aus and "Vorschlag" in aus
    assert len(list((tmp_path / "aus").glob("*_markiert.jpg"))) == 1


def test_diagnose_mit_aktuellem_profil(tmp_path, capsys):
    from pathlib import Path
    repo = Path(__file__).resolve().parent.parent
    code = main(["--bild", str(repo / "testdaten" / "dragonball" / "yajirobi_einzeilig.jpg"),
                 "--ausgabe", str(tmp_path), "--kein-ocr"])
    assert code == 0
    assert "Box ERKANNT" in capsys.readouterr().out


def test_diagnose_trennt_den_namen_ab(tmp_path, capsys, monkeypatch):
    """Der Testfall-Eintrag nennt, was vorgelesen wird, also ohne „Lukas:“ (#35)."""
    from pathlib import Path

    from vorleser import ocr

    class Ocr:
        def lies(self, rgb):
            return "Lukas: Hey, warte!"

    monkeypatch.setattr(ocr, "Texterkennung", Ocr)
    repo = Path(__file__).resolve().parent.parent
    ordner = repo / "testdaten" / "pokemongopikachu"
    galerie = yaml.safe_load((ordner / "galerie.yaml").read_text(encoding="utf-8"))
    bild = ordner / next(e["bild"] for e in galerie if e["erwartet"] == "Dialogbox")
    main(["--profil", "pokemongopikachu", "--bild", str(bild), "--ausgabe", str(tmp_path)])
    aus = capsys.readouterr().out
    assert "Name (wird nicht vorgelesen): Lukas" in aus
    assert 'text: "Hey, warte!"' in aus.split("Als Testfall")[1]  # nur der Bereich mit Box, einmal
