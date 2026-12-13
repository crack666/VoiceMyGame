"""Laeuft AUF DEM TV (python3 3.10, nur Standardbibliothek): stehender Kanal fuer Ansagen
ueber den Sprachausgang ptts (Issue #4).

Das TV-Mikrofon taugt nicht als Messgeraet: hw:1,0 haelt LGs voiceinput_sound (Jarvis'
Satellit), und dessen bereinigter Strom rechnet den TV-Ton heraus (gemessen 13.12.2026).
Gemessen wird deshalb in PulseAudio: "Stream started." von pacat -v plus die Latenz des
Sinks ptts (Befehl L).

Steuerung ueber stdin in Rahmen: 1 Byte Art, 4 Byte Laenge (big endian), Nutzlast.
    T  Zeitabgleich       -> {"ev":"pong","t":...}
    M  Mikro an (JSON {"rate":22050}); nur falls hw:1,0 frei ist
    m  Mikro aus          -> {"ev":"mikro","datei":...,"bytes":...,"t0":...}
    L  Zustand und Latenz des Sinks ptts -> {"ev":"sink","text":...}
    S  pacat starten (JSON {"latenz_ms":200,"rate":24000,"kanaele":1})
    D  PCM s16le an pacat
    E  pacat-Eingang schliessen (Ansage spielt zu Ende)
    A  pacat sofort beenden (Abbruch)
    Q  Ende
Antworten als JSON-Zeilen auf stdout, alle Zeiten time.monotonic() des TV.
"""
import json
import os
import queue
import struct
import subprocess
import sys
import threading
import time

MIKRO_DATEI = "/tmp/vl_mikro.raw"
aus_lock = threading.Lock()


def melde(**kw):
    kw.setdefault("t", time.monotonic())
    with aus_lock:
        sys.stdout.write(json.dumps(kw) + "\n")
        sys.stdout.flush()


def lies_genau(f, n):
    daten = b""
    while len(daten) < n:
        stueck = f.read(n - len(daten))
        if not stueck:
            return None
        daten += stueck
    return daten


class Mikro:
    def __init__(self, rate):
        self.rate = rate
        self.bps = rate * 2 * 4  # S32_LE, 2 Kanaele (Pflicht laut lg-c2-webos README)
        self.t0 = None
        self.anzahl = 0
        self.proc = subprocess.Popen(
            ["arecord", "-q", "-D", "hw:1,0", "-f", "S32_LE", "-r", str(rate), "-c", "2", "-t", "raw"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        self.datei = open(MIKRO_DATEI, "wb")
        self.faden = threading.Thread(target=self._lauf, daemon=True)
        self.faden.start()

    def _lauf(self):
        fd = self.proc.stdout.fileno()
        while True:
            stueck = os.read(fd, 4096)
            if not stueck:
                break
            jetzt = time.monotonic()
            self.datei.write(stueck)
            self.anzahl += len(stueck)
            # Probe i wird bei t0 + i/rate aufgenommen und erst danach gelesen:
            # t0 <= Lesezeit - bisherige Dauer. Das Minimum ist die engste Schranke.
            kandidat = jetzt - self.anzahl / self.bps
            if self.t0 is None or kandidat < self.t0:
                self.t0 = kandidat

    def stopp(self):
        self.proc.terminate()
        self.proc.wait()
        self.faden.join(timeout=2)
        self.datei.close()
        melde(ev="mikro", datei=MIKRO_DATEI, bytes=self.anzahl, t0=self.t0, rate=self.rate)


class Ansage:
    def __init__(self, latenz_ms, rate, kanaele):
        self.erste = True
        # Eigener Schreibfaden: pacat liest nur so schnell, wie es spielt. Schriebe die
        # Hauptschleife selbst, stuende sie bei vollem Rohr und laese keinen Abbruch (A).
        self.schlange = queue.Queue()
        self.proc = subprocess.Popen(
            ["pacat", "-v", "--raw", "--format=s16le", "--rate=%d" % rate, "--channels=%d" % kanaele,
             "--latency-msec=%d" % latenz_ms, "--device=ptts"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, bufsize=0)
        melde(ev="pacat_start", pid=self.proc.pid)
        threading.Thread(target=self._stderr, daemon=True).start()
        threading.Thread(target=self._warte, daemon=True).start()
        threading.Thread(target=self._schreibe, daemon=True).start()

    def _schreibe(self):
        while True:
            b = self.schlange.get()
            try:
                if b is None:
                    self.proc.stdin.close()
                    return
                self.proc.stdin.write(b)
            except (BrokenPipeError, ValueError):
                return

    def _stderr(self):
        for zeile in iter(self.proc.stderr.readline, b""):
            melde(ev="pacat", text=zeile.decode("utf-8", "replace").strip())

    def _warte(self):
        rc = self.proc.wait()
        melde(ev="pacat_ende", rc=rc)

    def daten(self, b):
        self.schlange.put(b)
        if self.erste:
            self.erste = False
            melde(ev="erste_daten")

    def schliessen(self):
        self.schlange.put(None)

    def abbrechen(self):
        self.proc.kill()
        melde(ev="abgebrochen")
        self.schlange.put(None)


def main():
    eingang = sys.stdin.buffer
    mikro = ansage = None
    melde(ev="bereit")
    while True:
        kopf = lies_genau(eingang, 5)
        if kopf is None:
            break
        art, laenge = kopf[:1], struct.unpack(">I", kopf[1:])[0]
        last = lies_genau(eingang, laenge) if laenge else b""
        if art == b"T":
            melde(ev="pong")
        elif art == b"M":
            mikro = Mikro(json.loads(last or b"{}").get("rate", 22050))
        elif art == b"m" and mikro:
            mikro.stopp()
            mikro = None
        elif art == b"S":
            a = json.loads(last or b"{}")
            ansage = Ansage(a.get("latenz_ms", 200), a.get("rate", 24000), a.get("kanaele", 1))
        elif art == b"D" and ansage:
            ansage.daten(last)
        elif art == b"E" and ansage:
            ansage.schliessen()
        elif art == b"A" and ansage:
            ansage.abbrechen()
        elif art == b"L":
            aus = subprocess.run(["pactl", "list", "sinks"], capture_output=True).stdout.decode()
            block = aus.split("Name: ptts", 1)[-1].split("\nSink #", 1)[0]
            zeilen = [z.strip() for z in block.splitlines() if z.strip().startswith(("State", "Latency"))]
            melde(ev="sink", text=" | ".join(zeilen))
        elif art == b"Q":
            break
    if ansage and ansage.proc.poll() is None:
        ansage.proc.kill()
    if mikro:
        mikro.stopp()


if __name__ == "__main__":
    main()
