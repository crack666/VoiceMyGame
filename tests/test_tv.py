"""Fehlermeldungen des TV-Kanals (Issue #29). Nichts hier baut eine echte Verbindung auf."""
import subprocess

import pytest

from vorleser.tv import TvFehler, TvKanal, verbindungsgrund

AUFRUF = ["ssh", "-o", "BatchMode=yes", "root@192.0.2.1", "cat > /tmp/spiel_vorleser_helfer.py"]


def ssh_fehler(stderr: bytes, code: int = 255) -> subprocess.CalledProcessError:
    return subprocess.CalledProcessError(code, AUFRUF, output=b"", stderr=stderr)


@pytest.mark.parametrize("stderr, erwartet", [
    # gemessen 15.12.2026 bei ausgeschaltetem TV, aus WSL mit \r am Zeilenende
    (b"ssh: connect to host 192.0.2.1 port 22: Connection timed out\r\n",
     "aus oder im Standby (Connection timed out)"),
    (b"ssh: connect to host 192.0.2.1 port 22: No route to host\n",
     "aus oder im Standby (No route to host)"),
    (b"ssh: connect to host 192.0.2.1 port 22: Connection refused\n",
     "an, aber ohne SSH (Root-Zugang nach einem Update weg?) (Connection refused)"),
    (b"root@192.0.2.1: Permission denied (publickey).\n",
     "SSH-Schlüssel abgelehnt (Permission denied (publickey).)"),
    (b"ssh: Could not resolve hostname fernseher: Name or service not known\n",
     "Adresse unbekannt, VORLESER_TV in .env prüfen (Name or service not known)"),
    (b"", "nicht erreichbar (ssh endete mit 255)"),
])
def test_ssh_grund_statt_befehl(stderr, erwartet):
    grund = verbindungsgrund(ssh_fehler(stderr))
    assert grund == erwartet
    assert "Command" not in grund and "BatchMode" not in grund


def test_zeitueberschreitung():
    assert verbindungsgrund(subprocess.TimeoutExpired(AUFRUF, 15)) == "antwortet nicht (keine Antwort in 15 s)"


def test_kanal_merkt_sich_den_kurzen_grund(monkeypatch):
    kanal = TvKanal("root@192.0.2.1")

    def scheitert():
        raise ssh_fehler(b"ssh: connect to host 192.0.2.1 port 22: Connection timed out\n")

    monkeypatch.setattr(kanal, "_verbinde", scheitert)
    with pytest.raises(TvFehler, match="aus oder im Standby"):
        kanal.screenshot()
    assert kanal.letzter_fehler == "aus oder im Standby (Connection timed out)"
    # innerhalb von 5 s kein neuer Versuch, aber derselbe kurze Grund
    with pytest.raises(TvFehler, match=r"^aus oder im Standby \(Connection timed out\)$"):
        kanal.screenshot()


# --- Fehlerausgabe des Helfers (Issue #21) ---------------------------------------------------
# Ein falsches "ssh" als Python-Skript: Hochladen schluckt stdin, der Kanal startet je nach
# Fall den echten Helfer lokal oder spielt den Abriss nach, den ssh selbst meldet.

import logging  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

from vorleser import tv as tv_modul  # noqa: E402
from vorleser.__main__ import protokoll_einrichten  # noqa: E402
from vorleser.ablauf import Sprecher  # noqa: E402

FALSCHES_SSH = r'''
import json, struct, subprocess, sys
args = sys.argv[1:]
befehl = args[-1]
if befehl.startswith("cat > "):
    sys.stdin.buffer.read()
    sys.exit(0)
loglevel = [a for a in args if a.startswith("LogLevel=")]
sys.stderr.write("loglevel=%s\n" % ",".join(loglevel)); sys.stderr.flush()
if FALL == "helfer":
    sys.exit(subprocess.call([sys.executable, "-u", HELFER]))
k = b'{"ev": "bereit", "pid": 1}'
sys.stdout.buffer.write(struct.pack(">II", len(k), 0) + k); sys.stdout.buffer.flush()
if FALL == "ansage":  # erst bei "E" (Eingabe zu) das Ende der Ansage melden, der Kanal bleibt stehen
    while True:
        art, n = struct.unpack(">cI", sys.stdin.buffer.read(5))
        last = sys.stdin.buffer.read(n)
        if art == b"S":
            aid = json.loads(last)["id"]
        elif art == b"E":
            k = json.dumps({"ev": "ansage_ende", "id": aid}).encode()
            sys.stdout.buffer.write(struct.pack(">II", len(k), 0) + k); sys.stdout.buffer.flush()
        elif art == b"Q":
            sys.exit(0)
sys.stdin.buffer.read(1)  # wartet auf den ersten Befehl, dann "reisst" die Verbindung
sys.stderr.write("Timeout, server 192.0.2.1 not responding.\r\n"); sys.stderr.flush()
sys.exit(255)
'''


def falscher_kanal(tmp_path: Path, fall: str) -> TvKanal:
    skript = tmp_path / "ssh.py"
    skript.write_text(f"FALL = {fall!r}\nHELFER = {str(tv_modul.HELFER)!r}\n" + FALSCHES_SSH, encoding="utf-8")
    kanal = TvKanal("root@192.0.2.1")
    kanal.ssh = [sys.executable, str(skript), *tv_modul.SSH_OPTIONEN]
    return kanal


def warte_auf(caplog, text: str, sekunden: float = 10) -> str:
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if text in caplog.text:
            return caplog.text
        time.sleep(0.05)
    raise AssertionError(f"{text!r} nicht im Log:\n{caplog.text}")


def test_abriss_mit_grund_und_exit_code_im_log(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="vorleser.tv")
    kanal = falscher_kanal(tmp_path, "abriss")
    with pytest.raises(TvFehler):
        kanal.screenshot(timeout=5)
    log = warte_auf(caplog, "TV-Kanal beendet")
    assert "TV-Helfer: Timeout, server 192.0.2.1 not responding." in log
    assert "TV-Kanal beendet (ssh rc=255: Verbindung)" in log
    # stderr steht vor der Abriss-Meldung, sonst liest man den Grund erst nach der Folge
    assert log.index("not responding") < log.index("TV-Kanal beendet")
    # der stehende Kanal laeuft mit LogLevel=INFO, sonst verschweigt ssh den Timeout
    assert "TV-Helfer: loglevel=LogLevel=INFO" in log
    assert list(kanal.letzte_fehlerausgabe)[-1] == "Timeout, server 192.0.2.1 not responding."


def test_abriss_beendet_die_ansage(tmp_path, caplog):
    """Der Helfer kann das Ende nicht mehr melden. Bliebe die Ansage stehen, wartete die Antwortliste
    weiter auf sie (#25), und die Web-Oberflaeche zeigte „spricht“."""
    kanal = falscher_kanal(tmp_path, "abriss")
    sprecher = Sprecher(kanal, lambda: None)
    kanal.ansage_start(24000)
    sprecher.aktiv = {"nr": 1, "text": "Hallo", "bereich": "Dialog", "erzeugt": True}
    warte_auf(caplog, "TV-Kanal beendet")
    assert not kanal.ansage_laeuft
    assert not sprecher.beschaeftigt(ausser="Antworten")


def test_ansage_ohne_verbindung_laeuft_nicht(monkeypatch):
    kanal = TvKanal("root@192.0.2.1")

    def scheitert():
        raise ssh_fehler(b"ssh: connect to host 192.0.2.1 port 22: No route to host\n")

    monkeypatch.setattr(kanal, "_verbinde", scheitert)
    with pytest.raises(TvFehler):
        kanal.ansage_start(24000)
    assert not kanal.ansage_laeuft


def test_ansage_laeuft_bis_der_helfer_das_ende_meldet(tmp_path, caplog):
    kanal = falscher_kanal(tmp_path, "ansage")
    kanal.ansage_start(24000)
    assert kanal.ansage_laeuft
    kanal.ansage_ende()
    ende = time.monotonic() + 10
    while kanal.ansage_laeuft and time.monotonic() < ende:
        time.sleep(0.02)
    assert kanal.verbunden and not kanal.ansage_laeuft
    kanal.schliessen()
    warte_auf(caplog, "TV-Kanal beendet")  # sonst landet die Zeile im Log des naechsten Tests


def test_rest_der_ansage_geht_nicht_an_den_neuen_kanal(tmp_path, caplog):
    """Nach einem Abriss kennt der neue Helfer die Ansage nicht und verwirft ihren Rest. Der Sprecher
    muss davon erfahren, sonst gilt sie als vorgelesen."""
    kanal = falscher_kanal(tmp_path, "ansage")
    kanal.ansage_start(24000)
    kanal._proc.kill()
    warte_auf(caplog, "TV-Kanal beendet")
    kanal._letzter_versuch = float("-inf")  # die 5 s Sperre ist vorbei
    kanal._sicher()  # der naechste Screenshot baut den Kanal neu auf
    with pytest.raises(TvFehler):
        kanal.ansage_daten(b"\0\0")
    with pytest.raises(TvFehler):
        kanal.ansage_ende()
    caplog.clear()
    kanal.schliessen()
    warte_auf(caplog, "TV-Kanal beendet")


def test_echter_helfer_meldet_sein_ende(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="vorleser.tv")
    kanal = falscher_kanal(tmp_path, "helfer")
    kanal._sicher()
    assert "TV-Kanal steht" in caplog.text
    kanal._proc.stdin.close()  # wie ein Abriss auf dem Weg zum TV
    log = warte_auf(caplog, "TV-Kanal beendet")
    assert "endet: stdin zu" in log
    assert "TV-Kanal beendet (ssh rc=0: Helfer)" in log


def test_protokoll_datei_mit_zeitstempel(tmp_path):
    datei = protokoll_einrichten(tmp_path / "protokoll")
    logger = logging.getLogger("vorleser.tv")
    handler = logger.handlers[-1]
    try:
        assert isinstance(handler, logging.handlers.RotatingFileHandler)
        assert handler.maxBytes == 1_000_000 and handler.backupCount == 5
        alt = logger.level
        logger.setLevel(logging.INFO)
        logger.warning("TV-Helfer: Probe")
        logger.setLevel(alt)
        handler.flush()
        zeile = datei.read_text(encoding="utf-8").strip()
        assert zeile.endswith("WARNING vorleser.tv: TV-Helfer: Probe")
        assert zeile[:4].isdigit() and zeile[4] == "-"  # 2026-12-18 01:23:45,678 ...
    finally:
        logger.removeHandler(handler)
        handler.close()


def test_protokoll_leer_heisst_aus():
    assert protokoll_einrichten(None) is None
