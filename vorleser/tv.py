"""Verbindung zum LG C2: ein stehender SSH-Kanal zu tv_helfer.py (Protokoll dort).

TvAttrappe ersetzt den TV in Tests und spielt nie Ton ab.
"""
from __future__ import annotations

import itertools
import json
import logging
import shlex
import struct
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

log = logging.getLogger(__name__)

HELFER = Path(__file__).with_name("tv_helfer.py")
HELFER_TV = "/tmp/spiel_vorleser_helfer.py"
SSH_OPTIONEN = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "LogLevel=ERROR",
                "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=2"]
# Fuer den stehenden Kanal LogLevel=INFO: ssh meldet "Timeout, server ... not responding" nur
# auf INFO, mit ERROR riss der Kanal ohne Grund ab (Issue #21).
KANAL_LOGLEVEL = "LogLevel=INFO"


class TvFehler(RuntimeError):
    pass


# ssh meldet den Grund als letzte Zeile auf stderr, etwa
# "ssh: connect to host 192.168.178.59 port 22: Connection timed out" (gemessen 15.12.2026, TV aus).
SSH_GRUENDE = [
    (("Connection timed out", "No route to host", "Host is down", "Network is unreachable"),
     "aus oder im Standby"),
    (("Connection refused",), "an, aber ohne SSH (Root-Zugang nach einem Update weg?)"),
    (("Permission denied",), "SSH-Schlüssel abgelehnt"),
    (("Could not resolve hostname",), "Adresse unbekannt, VORLESER_TV in .env prüfen"),
]


def verbindungsgrund(e: Exception) -> str:
    """Kurzer Grund in Alltagssprache statt des ganzen ssh-Aufrufs (Issue #29)."""
    if isinstance(e, subprocess.TimeoutExpired):
        return f"antwortet nicht (keine Antwort in {e.timeout:.0f} s)"
    if not isinstance(e, subprocess.CalledProcessError):
        return str(e)
    roh = e.stderr.decode("utf-8", "replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
    zeilen = [z.strip() for z in roh.splitlines() if z.strip()]
    zeile = zeilen[-1] if zeilen else ""
    ursache = zeile.rsplit(": ", 1)[-1] if zeile else f"ssh endete mit {e.returncode}"
    for muster, grund in SSH_GRUENDE:
        if any(m in zeile for m in muster):
            return f"{grund} ({ursache})"
    return f"nicht erreichbar ({ursache})"


class TvKanal:
    """Thread-sicher. Baut den Kanal bei Bedarf neu auf (hoechstens alle 5 s ein Versuch).

    stumm=True: Ansagen werden nur gezaehlt, nicht an den TV geschickt (Pruefen ohne Ton)."""

    def __init__(self, host: str, ssh_optionen: list[str] | None = None,
                 stumm: bool = False):
        self.host = host
        self.ssh = ["ssh", *(ssh_optionen if ssh_optionen is not None else SSH_OPTIONEN)]
        self.stumm = stumm
        self._proc: subprocess.Popen | None = None
        self._sende_lock = threading.Lock()
        self._aufbau_lock = threading.Lock()
        self._warten: dict[int, dict] = {}
        self._ids = itertools.count(1)
        self._letzter_versuch = 0.0
        self.letzter_fehler: str | None = None
        self._ansage_an = False
        self._ansage_id = None
        self._ansage_proc: subprocess.Popen | None = None  # der Kanal, ueber den die Ansage laeuft
        self.letzte_fehlerausgabe: deque[str] = deque(maxlen=20)  # stderr von ssh und Helfer (#21)

    # --- Kanal ---

    @property
    def verbunden(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def ansage_laeuft(self) -> bool:
        """Bis der TV das Ende meldet, also auch waehrend er noch ausspielt. Reisst der Kanal ab, endet
        die Ansage mit ihm: Der Helfer bricht sie ab, seine Meldung kommt nicht mehr an. Bliebe sie als
        laufend stehen, wartete eine Antwortliste weiter auf ihr Ende (#25)."""
        if not self._ansage_an or self.stumm:
            return self._ansage_an
        return self._ansage_proc is self._proc and self.verbunden

    def _sicher(self):
        if self.verbunden:
            return
        with self._aufbau_lock:
            if self.verbunden:
                return
            if time.monotonic() - self._letzter_versuch < 5:
                raise TvFehler(self.letzter_fehler or "TV nicht verbunden")
            self._letzter_versuch = time.monotonic()
            try:
                self._verbinde()
                self.letzter_fehler = None
            except Exception as e:
                self.letzter_fehler = verbindungsgrund(e)
                self._beende()
                raise TvFehler(self.letzter_fehler) from e

    def _verbinde(self):
        subprocess.run([*self.ssh, self.host, f"cat > {HELFER_TV}"], input=HELFER.read_bytes(),
                       capture_output=True, check=True, timeout=15)
        kanal_ssh = [KANAL_LOGLEVEL if o.startswith("LogLevel=") else o for o in self.ssh]
        self._proc = subprocess.Popen([*kanal_ssh, "-T", self.host, f"python3 -u {shlex.quote(HELFER_TV)}"],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, bufsize=0)
        bereit = threading.Event()
        fehler_gelesen = threading.Event()
        threading.Thread(target=self._lies_fehler, args=(self._proc, fehler_gelesen), daemon=True).start()
        threading.Thread(target=self._lies, args=(self._proc, bereit, fehler_gelesen), daemon=True).start()
        if not bereit.wait(10):
            raise TvFehler("TV-Helfer meldet sich nicht")
        log.info("TV-Kanal steht")

    def _lies_fehler(self, proc: subprocess.Popen, fertig: threading.Event):
        """Jede Zeile auf stderr (ssh selbst und der Helfer) ins Log, sonst ist ein Abriss nicht zu deuten (#21)."""
        try:
            for roh in iter(proc.stderr.readline, b""):
                zeile = roh.decode("utf-8", "replace").rstrip()
                if zeile:
                    self.letzte_fehlerausgabe.append(zeile)
                    log.warning("TV-Helfer: %s", zeile)
        except (OSError, ValueError) as e:
            log.warning("TV-Helfer: stderr nicht lesbar: %s", e)
        finally:
            fertig.set()

    def _lies(self, proc: subprocess.Popen, bereit: threading.Event,
              fehler_gelesen: threading.Event | None = None):
        strom = proc.stdout
        while True:
            kopf = _lies_genau(strom, 8)
            if kopf is None:
                break
            lk, ld = struct.unpack(">II", kopf)
            k = _lies_genau(strom, lk)
            d = _lies_genau(strom, ld) if ld else b""
            if k is None or d is None:
                break
            ereignis = json.loads(k)
            ev = ereignis.get("ev")
            if ev == "bereit":
                bereit.set()
            elif ev == "ansage_ende" and ereignis.get("id") == self._ansage_id:
                self._ansage_an = False
            warter = self._warten.get(ereignis.get("id")) if ev in ("bild", "vordergrund", "fehler") else None
            if warter is not None:
                warter["antwort"] = (ereignis, d)
                warter["fertig"].set()
        log.warning("TV-Kanal beendet (%s)", _ende_grund(proc, fehler_gelesen))
        for w in list(self._warten.values()):
            w["fertig"].set()

    def _sende(self, art: bytes, last: bytes = b""):
        self._sicher()
        with self._sende_lock:
            try:
                self._proc.stdin.write(art + struct.pack(">I", len(last)) + last)
                self._proc.stdin.flush()
            except (BrokenPipeError, OSError, AttributeError) as e:
                self._beende()
                raise TvFehler(f"TV-Kanal abgerissen: {e}") from e

    def _anfrage(self, art: bytes, timeout: float) -> tuple[dict, bytes]:
        aid = next(self._ids)
        warter = {"fertig": threading.Event(), "antwort": None}
        self._warten[aid] = warter
        try:
            self._sende(art, json.dumps({"id": aid}).encode())
            if not warter["fertig"].wait(timeout) or warter["antwort"] is None:
                raise TvFehler("TV antwortet nicht")
            ereignis, daten = warter["antwort"]
            if ereignis.get("ev") == "fehler":
                raise TvFehler(ereignis.get("text", "Fehler auf dem TV"))
            return ereignis, daten
        finally:
            self._warten.pop(aid, None)

    def _beende(self):
        p, self._proc = self._proc, None
        if p is not None and p.poll() is None:
            p.kill()

    def schliessen(self):
        if self.verbunden:
            try:
                self._sende(b"Q")
            except TvFehler:
                pass
        self._beende()

    # --- Bild ---

    def screenshot(self, timeout: float = 6.0) -> bytes:
        ereignis, daten = self._anfrage(b"B", timeout)
        if not ereignis.get("ok") or not daten:
            raise TvFehler("Screenshot fehlgeschlagen")
        return daten

    def vordergrund(self, timeout: float = 6.0) -> str:
        ereignis, _ = self._anfrage(b"V", timeout)
        return ereignis.get("app", "")

    # --- Ton ---

    def ansage_start(self, rate: int, latenz_ms: int = 200):
        self._ansage_id = next(self._ids)
        self._ansage_an = True
        if not self.stumm:
            self._sende(b"S", json.dumps({"id": self._ansage_id, "rate": rate, "latenz_ms": latenz_ms}).encode())
            self._ansage_proc = self._proc

    def _ansage_kanal_pruefen(self):
        """Riss der Kanal seit ansage_start ab, kennt der neue Helfer die Ansage nicht und verwirft den
        Rest still. Der Sprecher muss das erfahren, sonst gilt sie als vorgelesen."""
        if self._ansage_proc is not self._proc or not self.verbunden:
            raise TvFehler("TV-Kanal waehrend der Ansage abgerissen")

    def ansage_daten(self, pcm: bytes):
        if not self.stumm:
            self._ansage_kanal_pruefen()
            self._sende(b"D", pcm)

    def ansage_ende(self):
        if self.stumm:
            self._ansage_an = False
        else:
            self._ansage_kanal_pruefen()
            self._sende(b"E")

    def ansage_abbruch(self):
        if self.stumm:
            self._ansage_an = False
        elif self.verbunden:
            self._sende(b"A")


def _ende_grund(proc: subprocess.Popen, fehler_gelesen: threading.Event | None) -> str:
    """Exit-Code von ssh: 255 = ssh selbst (Netz, Zeitueberschreitung), sonst der des Helfers.
    Ist ssh nach 5 s noch nicht beendet, endete nur die Ausgabe."""
    try:
        rc = proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        return "ssh laeuft noch, Ausgabe zu"
    if fehler_gelesen is not None:
        fehler_gelesen.wait(2)  # letzte stderr-Zeilen stehen vor dieser Meldung im Log
    if rc == 255:
        return "ssh rc=255: Verbindung"
    if rc is not None and rc < 0:
        return f"ssh rc={rc}: vom Dienst beendet"
    return f"ssh rc={rc}: Helfer"


def _lies_genau(strom, n: int) -> bytes | None:
    daten = b""
    while len(daten) < n:
        stueck = strom.read(n - len(daten))
        if not stueck:
            return None
        daten += stueck
    return daten


class TvAttrappe:
    """Spielt Bilder der Reihe nach ab (das letzte bleibt stehen) und zeichnet Ansagen auf."""

    def __init__(self, bilder: list[bytes] | None = None, app: str = "com.webos.app.hdmi4"):
        self.bilder = list(bilder or [])
        self.app = app
        self.verbunden = True
        self.stumm = True
        self.letzter_fehler = None
        self.ansage_laeuft = False
        self.ansagen: list[dict] = []
        self.screenshots = 0

    def screenshot(self, timeout: float = 6.0) -> bytes:
        if not self.bilder:
            raise TvFehler("keine Bilder")
        self.screenshots += 1
        return self.bilder.pop(0) if len(self.bilder) > 1 else self.bilder[0]

    def vordergrund(self, timeout: float = 6.0) -> str:
        return self.app

    def ansage_start(self, rate: int, latenz_ms: int = 200):
        if self.ansage_laeuft:
            self.ansagen[-1]["abgebrochen"] = True  # wie auf dem TV: neue Ansage beendet die alte
        self.ansage_laeuft = True
        self.ansagen.append({"rate": rate, "bytes": 0, "eingabe_zu": False, "abgebrochen": False})

    def ansage_daten(self, pcm: bytes):
        self.ansagen[-1]["bytes"] += len(pcm)

    def ansage_ende(self):
        # Eingabe zu; der TV spielt noch aus, bis ausgespielt() oder ein Abbruch kommt
        self.ansagen[-1]["eingabe_zu"] = True

    def ausgespielt(self):
        self.ansage_laeuft = False

    def ansage_abbruch(self):
        if self.ansage_laeuft:
            self.ansagen[-1]["abgebrochen"] = True
        self.ansage_laeuft = False

    def schliessen(self):
        pass
