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
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

HELFER = Path(__file__).with_name("tv_helfer.py")
HELFER_TV = "/tmp/spiel_vorleser_helfer.py"
SSH_OPTIONEN = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "LogLevel=ERROR",
                "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=2"]
# Fuer den stehenden Kanal LogLevel=INFO: ssh meldet "Timeout, server ... not responding" nur
# auf INFO, mit ERROR riss der Kanal ohne Grund ab (Issue #21).
KANAL_LOGLEVEL = "LogLevel=INFO"
# Bleibt eine Antwort aus, fragt der Dienst den Helfer selbst (Befehl P, ohne Umweg ueber den TV).
# Antwortet auch der nicht, ist die Verbindung tot und wird sofort neu aufgebaut. ssh merkt es sonst
# erst nach 30-45 s (ServerAlive 15 s x 2), so lange blieb jede Box stumm (#21).
PING_S = 3.0
ANTWORTEN = ("bild", "vordergrund", "fehler", "pong")
SENDE_S = 5.0        # so lange darf ein anderer Befehl die Leitung belegen
ZEILE_MAX = 300      # Zeichen je Zeile der Fehlerausgabe im Log


class TvFehler(RuntimeError):
    pass


# ssh meldet den Grund als letzte Zeile auf stderr, etwa
# "ssh: connect to host 192.0.2.1 port 22: Connection timed out" (gemessen 15.12.2026, TV aus).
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


def abrissgrund(rc: int | None, zeilen: list[str]) -> str:
    """Warum der stehende Kanal endete, in Alltagssprache fuer die Web-Oberflaeche. rc und zeilen wie
    im Log: 255 ist ssh selbst, alles andere der Helfer."""
    text = "\n".join(zeilen[-5:])
    if "not responding" in text or "Connection timed out" in text:
        return "antwortete nicht mehr (Netz oder WLAN)"
    if "Connection reset" in text or "closed by remote" in text or "Broken pipe" in text:
        return "hat die Verbindung getrennt (ausgeschaltet oder im Standby?)"
    if rc is not None and rc >= 0 and rc != 255:
        return "hat das Hilfsprogramm beendet"
    return "Verbindung abgerissen"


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
        self._sende_lock_kurz = threading.Lock()  # nur fuer den Wechsel von _proc beim Abriss
        self._aufbau_lock = threading.Lock()
        self._warten: dict[int, dict] = {}
        self._ids = itertools.count(1)
        self._letzter_versuch = 0.0
        self.letzter_fehler: str | None = None
        self._ansage_an = False
        self._ansage_id = None
        self._ansage_proc: subprocess.Popen | None = None  # der Kanal, ueber den die Ansage laeuft
        self.letzte_fehlerausgabe: deque[str] = deque(maxlen=20)  # stderr von ssh und Helfer (#21)
        self._zeile_n = 0  # so oft kam die letzte Zeile hintereinander
        self.abrisse = 0
        self.weg_seit: float | None = None  # seit wann ein Kanal fehlt, der schon einmal stand
        self.weg_grund: str | None = None
        # melder("tv_weg", grund=...) nach einem Abriss, melder("tv_da", nach_s=...) nach dem Wiederaufbau
        self.melder: Callable[..., None] | None = None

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
                grund = verbindungsgrund(e)
                if grund != self.letzter_fehler:  # nicht alle 5 s dieselbe Zeile, solange der TV aus ist
                    log.warning("TV-Kanal kommt nicht zustande: %s", grund)
                self.letzter_fehler = grund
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
        weg_seit, self.weg_seit, self.weg_grund = self.weg_seit, None, None
        if weg_seit is None:
            log.info("TV-Kanal steht")
        else:
            dauer = time.monotonic() - weg_seit
            log.info("TV-Kanal steht wieder nach %.1f s", dauer)
            self._melde("tv_da", nach_s=round(dauer))

    def _melde(self, art: str, **kw):
        if self.melder is not None:
            try:
                self.melder(art, **kw)
            except Exception:  # noqa: BLE001 - eine Meldung darf den Kanal nicht stoeren
                log.exception("Meldung zum TV-Kanal nicht zugestellt")

    def _abriss(self, proc: subprocess.Popen, grund: str):
        """Ein stehender Kanal ist ungewollt weg. Der naechste Zugriff baut ihn neu auf; laeuft das
        Vorlesen, ist das der naechste Takt."""
        with self._sende_lock_kurz:
            if self._proc is not proc:
                return  # schon behandelt oder von uns beendet
            self._proc = None
            self.abrisse += 1
            self.weg_seit, self.weg_grund = time.monotonic(), grund
            self._letzter_versuch = float("-inf")  # der erste Versuch danach sofort
        if proc.poll() is None:
            proc.kill()
        self._melde("tv_weg", grund=grund)

    def _lies_fehler(self, proc: subprocess.Popen, fertig: threading.Event):
        """Jede Zeile auf stderr (ssh selbst und der Helfer) ins Log, sonst ist ein Abriss nicht zu deuten (#21)."""
        try:
            for roh in iter(lambda: proc.stderr.readline(4096), b""):
                zeile = roh.decode("utf-8", "replace").rstrip()[:ZEILE_MAX]
                if zeile:
                    self._merke_zeile(zeile)
        except (OSError, ValueError) as e:
            log.warning("TV-Helfer: stderr nicht lesbar: %s", e)
        finally:
            fertig.set()

    def _merke_zeile(self, zeile: str):
        """Dieselbe Zeile in jedem Takt (Screenshot ohne Bild) fuellte sonst das Log und verdraengte den
        Grund des letzten Abrisses: nach der ersten nur noch jede zehnte, hundertste, ..."""
        gleich = bool(self.letzte_fehlerausgabe) and self.letzte_fehlerausgabe[-1] == zeile
        self._zeile_n = self._zeile_n + 1 if gleich else 1
        if not gleich:
            self.letzte_fehlerausgabe.append(zeile)
        if self._zeile_n == 1:
            log.warning("TV-Helfer: %s", zeile)
        elif str(self._zeile_n).strip("0") == "1":
            log.warning("TV-Helfer: %s (%d-mal hintereinander)", zeile, self._zeile_n)

    def _lies(self, proc: subprocess.Popen, bereit: threading.Event,
              fehler_gelesen: threading.Event | None = None):
        kaputt = False
        try:
            self._lies_ereignisse(proc.stdout, bereit)
        except Exception as e:  # noqa: BLE001 - Muell statt eines Kopfes, etwa eine Meldung der Shell am TV
            # Endete der Faden still, bliebe der Kanal scheinbar stehen und jede Anfrage liefe ins Leere.
            log.warning("TV-Kanal unlesbar: %s", type(e).__name__)
            kaputt = True
            proc.kill()
        ende = _ende_grund(proc, fehler_gelesen)
        log.warning("TV-Kanal beendet (%s)", ende)
        if bereit.is_set():
            self._abriss(proc, "schickte Unlesbares" if kaputt
                         else abrissgrund(proc.poll(), list(self.letzte_fehlerausgabe)))
        for w in list(self._warten.values()):
            if w["proc"] is proc:
                w["fertig"].set()

    def _lies_ereignisse(self, strom, bereit: threading.Event):
        while True:
            kopf = _lies_genau(strom, 8)
            if kopf is None:
                return
            lk, ld = struct.unpack(">II", kopf)
            if lk > 65536 or ld > 64 * 1024 * 1024:
                raise ValueError("Rahmen zu gross")
            k = _lies_genau(strom, lk)
            d = _lies_genau(strom, ld) if ld else b""
            if k is None or d is None:
                return
            ereignis = json.loads(k)
            ev = ereignis.get("ev")
            if ev == "bereit":
                bereit.set()
            elif ev == "ansage_ende" and ereignis.get("id") == self._ansage_id:
                self._ansage_an = False
            warter = self._warten.get(ereignis.get("id")) if ev in ANTWORTEN else None
            if warter is not None:
                warter["antwort"] = (ereignis, d)
                warter["fertig"].set()

    def _sende(self, art: bytes, last: bytes = b"") -> subprocess.Popen:
        """Liefert den Kanal, ueber den der Befehl ging."""
        self._sicher()
        proc = self._proc
        if proc is None:
            raise TvFehler("TV-Kanal abgerissen")
        if not self._sende_lock.acquire(timeout=SENDE_S):
            # Ein anderer Befehl haengt im vollen Rohr: Die Gegenseite nimmt nichts mehr ab.
            self._abriss(proc, "nahm nichts mehr an (Netz oder WLAN)")
            raise TvFehler("TV-Kanal haengt")
        try:
            proc.stdin.write(art + struct.pack(">I", len(last)) + last)
            proc.stdin.flush()
        except (OSError, ValueError) as e:  # BrokenPipe ist ein OSError; ValueError: schon geschlossen
            self._abriss(proc, abrissgrund(None, list(self.letzte_fehlerausgabe)))
            raise TvFehler(f"TV-Kanal abgerissen: {e}") from e
        finally:
            self._sende_lock.release()
        return proc

    def _anfrage(self, art: bytes, timeout: float) -> tuple[dict, bytes]:
        aid = next(self._ids)
        # proc sofort: Reisst der Kanal, bevor _sende zurueckkommt, muss der Leser den Wartenden wecken
        self._sicher()
        warter = {"fertig": threading.Event(), "antwort": None, "proc": self._proc}
        self._warten[aid] = warter
        try:
            warter["proc"] = proc = self._sende(art, json.dumps({"id": aid, "frist_s": timeout}).encode())
            if not warter["fertig"].wait(timeout) and art != b"P":
                self._nachfragen(proc)
            if warter["antwort"] is None:
                raise TvFehler("TV antwortet nicht")
            ereignis, daten = warter["antwort"]
            if ereignis.get("ev") == "fehler":
                raise TvFehler(ereignis.get("text", "Fehler auf dem TV"))
            return ereignis, daten
        finally:
            self._warten.pop(aid, None)

    def _nachfragen(self, proc: subprocess.Popen):
        """Eine Antwort blieb aus. Lebt der Helfer, haengt nur die Bildaufnahme des TVs, dann bleibt der
        Kanal (und eine laufende Ansage) stehen. Sonst neu verbinden. Wirft immer TvFehler."""
        if self._proc is not proc:
            raise TvFehler("TV-Kanal abgerissen")
        try:
            self._anfrage(b"P", PING_S)
        except TvFehler:
            log.warning("TV-Kanal: auch der Helfer antwortet nicht, verbinde neu")
            self._abriss(proc, "antwortete nicht mehr (Netz oder WLAN)")
            raise TvFehler("Verbindung zum Fernseher verloren") from None
        raise TvFehler("liefert gerade kein Bild (kein Signal am Eingang?)")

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
        elif self._ansage_proc is self._proc and self.verbunden:
            self._sende(b"A")  # riss der Kanal inzwischen, ist die Ansage mit ihm verstummt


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
        self.weg_seit = self.weg_grund = self.melder = None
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
