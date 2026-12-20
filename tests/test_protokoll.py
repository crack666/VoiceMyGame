"""Protokoll der Ansagen (Issue #42): Text, Bild und Ton je Ansage, Aufraeumen, Nachspielen.
Kein Test spricht am TV; die Stimme ist eine Attrappe."""
import datetime as dt
import io
import json
import shutil
import wave

import pytest
from conftest import REPO, StimmeAttrappe, jpeg
from fastapi.testclient import TestClient
from PIL import Image

from vorleser.galerie import Galerie
from vorleser.profil import Profilablage
from vorleser.protokoll import MB, Protokoll
from vorleser.tv import TvAttrappe
from vorleser.web import Dienst, erzeuge_app

A = "dragonball/oolong_wind.jpg"


class Uhr:
    def __init__(self, text: str = "2026-12-20 19:00:00"):
        self.zeit = dt.datetime.fromisoformat(text)

    def __call__(self):
        return self.zeit


def eintragen(p: Protokoll, text: str = "Hallo!", ton: bool = True, bild: bytes = b"\xff\xd8bild", **kw) -> str:
    m = p.beginne(bild, profil=kw.pop("profil", "spiel"), bereich="Dialogbox", text=text, **kw)
    if ton:
        m.ton(b"\0\0" * 24000, 24000)
    p.warte()
    return m.kennung


def test_eintrag_mit_bild_und_ton_ueberlebt_den_neustart(tmp_path):
    uhr = Uhr()
    kennung = eintragen(Protokoll(tmp_path, jetzt=uhr), "Hab's verstanden...", sprecher="Bodo")
    p = Protokoll(tmp_path, jetzt=uhr)  # neuer Dienst, selber Ordner
    e, = p.liste()
    assert e["id"] == kennung == "20261220-190000"
    assert (e["text"], e["sprecher"], e["ton_s"]) == ("Hab's verstanden...", "Bodo", 1.0)
    assert e["zeit"].startswith("2026-12-20T19:00:00")
    assert p.datei(kennung, ".jpg").read_bytes() == b"\xff\xd8bild"
    with wave.open(str(p.datei(kennung, ".wav"))) as w:
        assert (w.getframerate(), w.getnframes()) == (24000, 24000)


def test_zwei_ansagen_in_einer_sekunde(tmp_path):
    p = Protokoll(tmp_path, jetzt=Uhr())
    assert [eintragen(p, "Frage?"), eintragen(p, "Ja.")] == ["20261220-190000", "20261220-190000-2"]
    assert [e["text"] for e in p.liste()] == ["Ja.", "Frage?"]  # die neueste zuerst


def test_suchen_nach_tag_spiel_und_figur(tmp_path):
    uhr = Uhr("2026-12-19 10:00:00")
    p = Protokoll(tmp_path, jetzt=uhr)
    eintragen(p, "Gestern.", profil="dragonball")
    uhr.zeit += dt.timedelta(days=1)
    eintragen(p, "Uhuuuuuh!", sprecher="Kepora Gebora")
    assert p.tagesliste() == ["2026-12-20", "2026-12-19"]
    assert [e["text"] for e in p.liste(tag="2026-12-19")] == ["Gestern."]
    assert [e["text"] for e in p.liste(profil="dragonball")] == ["Gestern."]
    assert [e["text"] for e in p.liste(suche="kepora")] == ["Uhuuuuuh!"]
    assert p.liste(suche="Ganon") == []


def test_alte_tage_verschwinden(tmp_path):
    uhr = Uhr("2026-12-12 10:00:00")
    p = Protokoll(tmp_path, tage=7, jetzt=uhr)
    for _ in range(9):  # 12. bis 20.12.
        eintragen(p)
        uhr.zeit += dt.timedelta(days=1)
    assert p.tagesliste()[-1] == "2026-12-13"  # am 20. bleiben sieben Tage davor und heute
    assert len(p.tagesliste()) == 8


def test_zu_gross_dann_gehen_die_aeltesten_tage_nie_der_heutige(tmp_path):
    uhr = Uhr("2026-12-18 10:00:00")
    p = Protokoll(tmp_path, max_mb=3, jetzt=uhr)
    bild = b"x" * int(1.4 * MB)
    for _ in range(3):
        eintragen(p, ton=False, bild=bild)
        uhr.zeit += dt.timedelta(days=1)
    assert p.tagesliste() == ["2026-12-20", "2026-12-19"]
    uhr.zeit -= dt.timedelta(days=1)
    for _ in range(4):
        uhr.zeit += dt.timedelta(minutes=1)
        eintragen(p, ton=False, bild=bild)
    assert p.tagesliste() == ["2026-12-20"] and len(p.liste()) == 5


def test_aufraeumen_fasst_fremdes_nicht_an(tmp_path):
    (tmp_path / "behalten").mkdir()
    (tmp_path / "notiz.txt").write_text("bleibt", encoding="utf-8")
    (tmp_path / "2020-01-01").mkdir()
    Protokoll(tmp_path, jetzt=Uhr()).warte()
    assert sorted(x.name for x in tmp_path.iterdir()) == ["behalten", "notiz.txt"]


def test_halbe_zeile_nach_absturz(tmp_path):
    p = Protokoll(tmp_path, jetzt=Uhr())
    eintragen(p, "Ganz.")
    with (tmp_path / "2026-12-20" / "ansagen.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"id": "20261220-190101", "te')
    assert [e["text"] for e in p.liste()] == ["Ganz."]


def test_schreibfehler_haelt_nichts_auf(tmp_path):
    sperre = tmp_path / "protokoll"
    sperre.write_text("hier liegt eine Datei, kein Ordner", encoding="utf-8")
    p = Protokoll(sperre, jetzt=Uhr())
    eintragen(p)
    assert p.liste() == []


# --- Im Ablauf und ueber die Web-Oberflaeche ---

@pytest.fixture
def umgebung(tmp_path, ocr_attrappe, dragonball):
    profile = tmp_path / "profile"
    profile.mkdir()
    shutil.copy(REPO / "profile" / "dragonball.yaml", profile / "dragonball.yaml")
    tv, stimme = TvAttrappe([jpeg(A)]), StimmeAttrappe()
    dienst = Dienst(tv, Profilablage(profile), lambda: ocr_attrappe, lambda: stimme, takt=0.01,
                    galerie=Galerie(tmp_path / "testdaten"), protokoll=Protokoll(tmp_path / "protokoll"))
    dienst.lade_modelle(warten=True)
    dienst.vorleser.profil = dragonball
    with TestClient(erzeuge_app(dienst)) as client:
        yield client, dienst, tv, stimme, tmp_path
    dienst.vorleser.aus()


def vorlesen(dienst, bilder, bild=A):
    dienst.vorleser.schritt(bilder[bild], jpeg(bild))
    dienst.sprecher.faden.join(5)
    dienst.protokoll.warte()


def test_jede_ansage_steht_im_protokoll(umgebung, bilder):
    client, dienst, tv, stimme, _ = umgebung
    vorlesen(dienst, bilder)
    r = client.get("/api/protokoll").json()
    assert r["treffer"] == 1 and r["tage_max"] == 7 and len(r["tage"]) == 1
    e, = r["ansagen"]
    assert (e["profil"], e["bereich"], e["sprecher"]) == ("dragonball", "Dialogbox", "Oolong")
    assert e["text"] == stimme.texte[0] and e["rechteck"] == dienst.vorleser.profil.bereiche[0].text
    assert "abgebrochen_nach_s" not in e
    assert client.get(f"/api/protokoll/{e['id']}/bild.jpg").content == jpeg(A)
    klein = Image.open(io.BytesIO(client.get(f"/api/protokoll/{e['id']}/bild.jpg?klein=1").content))
    assert klein.size == (320, 180)
    with wave.open(io.BytesIO(client.get(f"/api/protokoll/{e['id']}/ton.wav").content)) as w:
        assert w.getnframes() * 2 == tv.ansagen[-1]["bytes"]  # genau das, was zum TV ging


def test_umschrift_der_stimme_steht_dabei(umgebung, bilder):
    client, dienst, _, stimme, _ = umgebung
    stimme.sprechtext = str.upper
    vorlesen(dienst, bilder)
    e, = client.get("/api/protokoll").json()["ansagen"]
    assert e["gesprochen"] == e["text"].upper() != e["text"]


def test_abbruch_steht_dabei(umgebung, bilder):
    client, dienst, *_ = umgebung
    vorlesen(dienst, bilder)
    assert dienst.sprecher.abbrechen()
    dienst.protokoll.warte()
    e, = client.get("/api/protokoll").json()["ansagen"]
    assert 0 <= e["abgebrochen_nach_s"] < 5 and e["ton_s"] == 0.3
    assert "ton_unvollstaendig" not in e  # schon ganz erzeugt, nur nicht zu Ende gehoert


def test_weggedrueckt_waehrend_der_ton_noch_entsteht(umgebung, bilder):
    client, dienst, _, stimme, _ = umgebung
    sprich = stimme.sprich

    def langsam(text, name=None):
        for i, stueck in enumerate(sprich(text, name)):
            if i == 1:
                dienst.sprecher.abbrechen()
            yield stueck
    stimme.sprich = langsam
    vorlesen(dienst, bilder)
    e, = client.get("/api/protokoll").json()["ansagen"]
    assert e["ton_unvollstaendig"] and e["ton_s"] == 0.2 and "abgebrochen_nach_s" in e


def test_nachsprechen_bleibt_am_tv_still(umgebung, bilder):
    client, dienst, tv, stimme, _ = umgebung
    vorlesen(dienst, bilder)
    kennung = client.get("/api/protokoll").json()["ansagen"][0]["id"]
    damals = stimme.stimmen[0]
    r = client.get(f"/api/protokoll/{kennung}/neu.wav", params={"stimme": "frau"})
    assert r.status_code == 200 and r.content[:4] == b"RIFF"
    assert stimme.texte[1] == stimme.texte[0] and stimme.stimmen[1] == "frau"
    client.get(f"/api/protokoll/{kennung}/neu.wav")
    assert stimme.stimmen[2] == damals
    client.get(f"/api/protokoll/{kennung}/neu.wav", params={"text": "Anders."})
    assert stimme.texte[3] == "Anders."
    assert client.get(f"/api/protokoll/{kennung}/neu.wav", params={"stimme": "goku"}).status_code == 404
    assert len(tv.ansagen) == 1
    assert client.get("/api/protokoll").json()["treffer"] == 1  # Nachspielen wird nicht protokolliert


def test_neu_lesen_zeigt_den_unterschied(umgebung, bilder):
    client, dienst, _, stimme, ordner = umgebung
    vorlesen(dienst, bilder)
    kennung = client.get("/api/protokoll").json()["ansagen"][0]["id"]
    r = client.post(f"/api/protokoll/{kennung}/lesen").json()
    assert r["gleich"] and r["box_da"] and r["text"] == stimme.texte[0]
    profil = json.loads(json.dumps(client.get("/api/profile/dragonball").json()))
    profil["bereiche"][0]["text"] = [0, 0, 50, 50]
    client.put("/api/profile/dragonball", json=profil)
    dienst.vorleser.aus()
    r = client.post(f"/api/protokoll/{kennung}/lesen").json()
    assert not r["gleich"] and r["text"] == ""
    assert len(stimme.texte) == 1


@pytest.mark.parametrize("box, erwartet", [(True, "Dialogbox"), (False, None)])
def test_bild_in_die_galerie_behalten(umgebung, bilder, box, erwartet):
    client, dienst, *_ = umgebung
    vorlesen(dienst, bilder)
    kennung = client.get("/api/protokoll").json()["ansagen"][0]["id"]
    e = client.post(f"/api/protokoll/{kennung}/galerie", json={"box": box}).json()["eintrag"]
    assert e["erwartet"] == erwartet and kennung in e["notiz"]
    assert client.get(f"/api/galerie/dragonball/{e['bild']}").content == jpeg(A)


@pytest.mark.parametrize("kennung, status", [("20200101-000000", 404), ("..", 404), ("quatsch", 422),
                                             ("20261220-190000.jpg", 422)])
def test_unbekannte_kennung(umgebung, kennung, status):
    client, *_ = umgebung
    assert client.get(f"/api/protokoll/{kennung}/bild.jpg").status_code == status
    assert client.get("/api/protokoll", params={"tag": "../.."}).status_code == 422


def test_ohne_protokoll_liest_er_weiter(umgebung, bilder):
    client, dienst, _, stimme, _ = umgebung
    dienst.protokoll = dienst.vorleser.protokoll = None
    dienst.vorleser.schritt(bilder[A], jpeg(A))
    dienst.sprecher.faden.join(5)
    assert len(stimme.texte) == 1
    assert client.get("/api/protokoll").status_code == 503
