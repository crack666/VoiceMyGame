"""Tempo, Lautstaerke, Pause und Ton auf einem anderen Geraet (Durchspielen vom 24.12.2026)."""
import threading
import time
import wave

import numpy as np
import pytest
from conftest import REPO, StimmeAttrappe

from vorleser.ablauf import Sprecher
from vorleser.klang import GeraetAusgabe, aufbereiten, lauter, pause_davor
from vorleser.tv import TvAttrappe

RATE = 24000


def stuecke(x: np.ndarray, n: int = 1920):
    b = (x * 32767).astype("<i2").tobytes()
    return [b[i:i + 2 * n] for i in range(0, len(b), 2 * n)]


def als_float(teile) -> np.ndarray:
    return np.frombuffer(b"".join(teile), "<i2") / 32768


def test_ohne_einstellung_bleibt_der_ton_bitgleich():
    ein = stuecke(np.random.default_rng(1).uniform(-0.5, 0.5, 10000))
    assert list(aufbereiten(ein, RATE)) == ein


@pytest.mark.parametrize("tempo", [0.7, 0.85, 1.2, 1.5])
def test_tempo_aendert_die_dauer_nicht_die_tonhoehe(tempo):
    x = 0.4 * np.sin(2 * np.pi * 220 * np.arange(RATE * 2) / RATE)
    y = als_float(aufbereiten(stuecke(x), RATE, tempo=tempo))
    assert abs(len(y) - len(x) / tempo) <= 2
    mitte = y[2000:-3000]
    spektrum = np.abs(np.fft.rfft(mitte * np.hanning(len(mitte))))
    assert abs(np.argmax(spektrum) * RATE / len(mitte) - 220) < 3
    # Keine Loecher und kein Knacken an den Nahtstellen
    huelle = np.abs(mitte[:len(mitte) // 240 * 240].reshape(-1, 240)).max(axis=1)
    assert huelle.min() > 0.3 and np.abs(np.diff(mitte)).max() < 0.05


@pytest.mark.parametrize("tempo", [0.8, 1.25])
def test_tempo_mit_echter_stimmprobe(tempo):
    with wave.open(str(REPO / "stimmen" / "frau.wav")) as w:
        rate, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), "<i2")[::w.getnchannels()] / 32768
    y = als_float(aufbereiten(stuecke(x), rate, tempo=tempo))
    assert abs(len(y) - len(x) / tempo) <= 2
    assert np.sqrt((y ** 2).mean()) == pytest.approx(np.sqrt((x ** 2).mean()), rel=0.12)


def test_stueckelung_ist_egal():
    x = 0.3 * np.sin(np.arange(30000) / 17)
    a = als_float(aufbereiten(stuecke(x, 480), RATE, tempo=1.3))
    b = als_float(aufbereiten(stuecke(x, 30000), RATE, tempo=1.3))
    assert np.array_equal(a, b)


def test_sehr_kurze_ansage():
    y = als_float(aufbereiten(stuecke(np.full(100, 0.2)), RATE, tempo=1.5))
    assert len(y) == 67


def test_lauter_uebersteuert_nicht():
    x = np.linspace(-1, 1, 2001)
    y = lauter(x, 2.0)
    assert np.abs(y).max() <= 1.0 and np.all(np.diff(y) >= 0)
    assert lauter(np.array([0.2]), 2.0)[0] == pytest.approx(0.4)
    assert lauter(np.array([0.9]), 0.5)[0] == pytest.approx(0.45)


def test_weiter_beginnt_zwischen_zwei_woertern():
    x = np.full(RATE * 3, 0.5)
    x[int(1.5 * RATE):int(1.6 * RATE)] = 0  # die Luecke zwischen zwei Woertern
    ton = (x * 32767).astype("<i2").tobytes()
    stelle = pause_davor(ton, 2 * int(2.0 * RATE), RATE) / 2 / RATE
    assert 1.49 <= stelle <= 1.6
    assert pause_davor(ton, 2 * int(0.3 * RATE), RATE) == 0  # kaum begonnen: von vorn


class TvEchtzeit(TvAttrappe):
    """Spielt so lange, wie der Ton dauert."""
    def __init__(self):
        super().__init__()
        self.ende = 0.0

    ansage_laeuft = property(lambda s: s.ansagen and not s.ansagen[-1]["abgebrochen"] and
                             (not s.ansagen[-1]["eingabe_zu"] or time.monotonic() < s.ende), lambda s, v: None)

    def ansage_start(self, rate, latenz_ms=200):
        super().ansage_start(rate)
        self.ende = time.monotonic()

    def ansage_daten(self, pcm):
        super().ansage_daten(pcm)
        self.ende += len(pcm) / 2 / RATE

    def ansage_abbruch(self):
        self.ansagen[-1]["abgebrochen"] = True


class Lang(StimmeAttrappe):
    """Zwei Sekunden Ton; mit tor haelt sie nach dem ersten Stueck an, bis das Tor aufgeht."""
    def __init__(self, tor=None):
        super().__init__()
        self.tor = tor

    def sprich(self, text, stimme=None):
        self.texte.append(text)
        for i in range(10):
            yield np.full(4800, 1000, "<i2").tobytes()
            if i == 0 and self.tor:
                self.tor.wait(5)


def test_pause_mitten_im_satz_und_weiter():
    tv = TvEchtzeit()
    s = Sprecher(tv, lambda: Lang())
    s.sprich("Langer Satz", bereich="Dialogbox", warten=True)
    time.sleep(0.3)
    assert s.pausiere() and not tv.ansage_laeuft
    assert s.beschaeftigt(ausser="Antworten")  # die Antwortliste wartet weiter
    assert not s.pausiere()
    time.sleep(0.2)
    assert s.weiter()
    assert len(tv.ansagen) == 2 and tv.ansagen[1]["eingabe_zu"]
    assert 96000 * 0.8 < tv.ansagen[1]["bytes"] <= 96000  # der Rest, hoechstens 1,6 s zurueck
    assert not s.weiter()


def test_pause_waehrend_die_stimme_noch_rechnet():
    tor = threading.Event()
    tv = TvEchtzeit()
    s = Sprecher(tv, lambda: Lang(tor))
    faden = s.sprich("Langer Satz", bereich="Dialogbox")
    while not tv.ansagen or not tv.ansagen[0]["bytes"]:
        time.sleep(0.01)
    assert s.pausiere()
    tor.set()
    faden.join(5)
    assert tv.ansagen[0]["bytes"] == 9600 and len(tv.ansagen) == 1  # in der Pause kommt nichts nach
    assert s.weiter()
    assert tv.ansagen[1]["bytes"] == 96000 and tv.ansagen[1]["eingabe_zu"]


def test_abriss_waehrend_der_tv_noch_spielt_wird_nachgeholt():
    """Die ganze Ansage ist verschickt, der TV spielt noch: Reisst der Kanal, fehlt dem Kind der Rest."""
    s = Sprecher(TvEchtzeit(), lambda: Lang())
    s.sprich("Langer Satz", bereich="Dialogbox", warten=True)
    s.verloren()
    assert s.ungehoert() == {"Dialogbox"}
    s.sprich("Langer Satz", bereich="Dialogbox", warten=True)
    s.aktiv["beginn"] -= 5  # laengst zu Ende gehoert
    s.verloren()
    assert s.ungehoert() == set()


def test_ton_auf_dem_geraet_statt_am_fernseher():
    tv = TvAttrappe()
    s = Sprecher(tv, lambda: Lang())
    s.waehle_ausgabe("geraet")
    vorher = s.geraet.stand()
    s.sprich("Hallo", bereich="Dialogbox", warten=True)
    neu = s.geraet.warte(vorher["nr"], vorher["gilt"], 1)
    assert neu == {"nr": 1, "gilt": True} and tv.ansagen == []
    pcm, rate = s.geraet.ton(1)
    assert len(pcm) == 96000 and rate == RATE
    assert s.beschaeftigt(ausser="Antworten")  # laeuft im Browser noch zwei Sekunden
    assert s.abbrechen()
    assert s.geraet.stand() == {"nr": 1, "gilt": False} and s.geraet.ton(1) is None
    s.waehle_ausgabe("tv")
    s.sprich("Hallo", warten=True)
    assert len(tv.ansagen) == 1


def test_lange_abfrage_kommt_ohne_neues_zurueck():
    g = GeraetAusgabe()
    assert not g.hoert_jemand
    t0 = time.monotonic()
    assert g.warte(0, False, 0.2) == {"nr": 0, "gilt": False}
    assert 0.15 < time.monotonic() - t0 < 2 and g.hoert_jemand


def test_pause_auf_dem_geraet_setzt_dort_fort_wo_es_dort_war():
    """Das Geraet spielt erst, wenn die Ansage ganz erzeugt ist. Die Rechenzeit galt sonst als gehoert,
    und nach der Pause fehlte dem Kind ein Stueck."""
    tor = threading.Event()
    s = Sprecher(TvAttrappe(), lambda: Lang(tor))
    s.waehle_ausgabe("geraet")
    faden = s.sprich("Langer Satz", bereich="Dialogbox")
    while not s.aktiv["ton"]:
        time.sleep(0.01)
    s.aktiv["beginn"] -= 1.9  # so lange rechnet die Stimme schon
    tor.set()
    faden.join(5)
    assert s.pausiere() and s.weiter()
    pcm, _ = s.geraet.ton(s.geraet.nr)
    assert len(pcm) == 96000  # nichts davon war schon zu hoeren
