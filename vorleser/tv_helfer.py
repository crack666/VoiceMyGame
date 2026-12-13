"""Laeuft AUF DEM LG C2 (python3 3.10, nur Standardbibliothek). Wird von vorleser/tv.py bei
jedem Verbindungsaufbau nach /tmp kopiert und ueber einen stehenden SSH-Kanal gestartet.

Befehle auf stdin: 1 Byte Art, 4 Byte Laenge (big endian), Nutzlast.
    B  Screenshot          JSON {"id": n}            -> ev "bild" + JPEG
    V  Vordergrund-App     JSON {"id": n}            -> ev "vordergrund"
    S  Ansage beginnen     JSON {"id": n, "rate": 24000, "latenz_ms": 200}
    D  PCM s16le mono fuer die laufende Ansage
    E  Ansage zu Ende geben (spielt aus)              -> ev "ansage_ende"
    A  Ansage sofort abbrechen                         -> ev "ansage_ende"
    Q  Ende
Antworten auf stdout: 4 Byte Laenge Kopf, 4 Byte Laenge Daten, Kopf (JSON), Daten.

Ton geht ueber pacat an den Sprachausgang ptts; LG senkt dabei den Spielton ab.
Screenshots per luna executeOneShot (method DISPLAY, auch vom HDMI-Eingang).
"""
import json
import os
import queue
import select
import struct
import subprocess
import sys
import threading
import time

BILD = "/tmp/spiel_vorleser_bild.jpg"
aus_lock = threading.Lock()


def melde(kopf, daten=b""):
    k = json.dumps(kopf).encode()
    with aus_lock:
        sys.stdout.buffer.write(struct.pack(">II", len(k), len(daten)) + k + daten)
        sys.stdout.buffer.flush()


def luna(url, payload, timeout=10.0):
    """stdin bleibt offen, bis die Antwort da ist: luna-send endet sonst bei stdin-EOF ohne Antwort."""
    p = subprocess.Popen(["luna-send", "-n", "1", url, payload], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    bereit, _, _ = select.select([p.stdout], [], [], timeout)
    zeile = p.stdout.readline() if bereit else b""
    p.stdin.close()
    try:
        p.wait(timeout=2)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
    return zeile.decode("utf-8", "replace").strip()


def luna_arbeiter(auftraege):
    """Ein Faden fuer alle luna-Aufrufe: ein Screenshot dauert ~0,5 s und darf den Ton nicht aufhalten."""
    arg = json.dumps({"path": BILD, "method": "DISPLAY", "format": "JPEG", "width": 1920, "height": 1080})
    while True:
        art, auftrag = auftraege.get()
        if art is None:
            return
        try:
            if art == b"B":
                t0 = time.time()
                antwort = luna("luna://com.webos.service.capture/executeOneShot", arg)
                daten = b""
                try:
                    with open(BILD, "rb") as f:
                        daten = f.read()
                    os.remove(BILD)
                except OSError:
                    pass
                melde({"ev": "bild", "id": auftrag.get("id"), "ms": round((time.time() - t0) * 1000),
                       "ok": '"returnValue":true' in antwort and bool(daten)}, daten)
            elif art == b"V":
                antwort = luna("luna://com.webos.applicationManager/getForegroundAppInfo", "{}")
                try:
                    app = json.loads(antwort).get("appId", "")
                except ValueError:
                    app = ""
                melde({"ev": "vordergrund", "id": auftrag.get("id"), "app": app})
        except Exception as e:  # noqa: BLE001 - der Kanal soll stehen bleiben
            melde({"ev": "fehler", "id": auftrag.get("id"), "text": repr(e)})


class Ansage:
    def __init__(self, aid, rate, latenz_ms):
        self.aid = aid
        self.abgebrochen = False
        # Eigener Schreibfaden: pacat liest nur so schnell, wie es spielt. Schriebe die
        # Hauptschleife selbst, stuende sie bei vollem Rohr und laese keinen Abbruch.
        self.schlange = queue.Queue()
        self.proc = subprocess.Popen(
            ["pacat", "--raw", "--format=s16le", "--rate=%d" % rate, "--channels=1",
             "--latency-msec=%d" % latenz_ms, "--device=ptts"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, bufsize=0)
        threading.Thread(target=self._schreibe, daemon=True).start()
        threading.Thread(target=self._warte, daemon=True).start()

    def _schreibe(self):
        while True:
            b = self.schlange.get()
            try:
                if b is None:
                    self.proc.stdin.close()
                    return
                self.proc.stdin.write(b)
            except (BrokenPipeError, ValueError, OSError):
                return

    def _warte(self):
        rc = self.proc.wait()
        melde({"ev": "ansage_ende", "id": self.aid, "rc": rc, "abgebrochen": self.abgebrochen})

    def laeuft(self):
        return self.proc.poll() is None

    def daten(self, b):
        self.schlange.put(b)

    def schliessen(self):
        self.schlange.put(None)

    def abbrechen(self):
        self.abgebrochen = True
        if self.laeuft():
            self.proc.kill()
        self.schlange.put(None)


def lies_genau(f, n):
    daten = b""
    while len(daten) < n:
        stueck = f.read(n - len(daten))
        if not stueck:
            return None
        daten += stueck
    return daten


def main():
    eingang = sys.stdin.buffer
    auftraege = queue.Queue()
    threading.Thread(target=luna_arbeiter, args=(auftraege,), daemon=True).start()
    ansage = None
    melde({"ev": "bereit", "pid": os.getpid()})
    while True:
        kopf = lies_genau(eingang, 5)
        if kopf is None:
            break
        art, laenge = kopf[:1], struct.unpack(">I", kopf[1:])[0]
        last = lies_genau(eingang, laenge) if laenge else b""
        if last is None:
            break
        if art in (b"B", b"V"):
            auftraege.put((art, json.loads(last or b"{}")))
        elif art == b"S":
            a = json.loads(last or b"{}")
            if ansage is not None:
                ansage.abbrechen()
            ansage = Ansage(a.get("id"), a.get("rate", 24000), a.get("latenz_ms", 200))
        elif art == b"D" and ansage is not None:
            ansage.daten(last)
        elif art == b"E" and ansage is not None:
            ansage.schliessen()
        elif art == b"A" and ansage is not None:
            ansage.abbrechen()
        elif art == b"Q":
            break
    if ansage is not None:
        ansage.abbrechen()
    auftraege.put((None, None))


if __name__ == "__main__":
    main()
