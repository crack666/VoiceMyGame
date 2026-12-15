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
