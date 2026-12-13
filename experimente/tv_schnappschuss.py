"""Laeuft AUF dem LG C2 (python3, nur Standardbibliothek).

Macht im Takt Screenshots per executeOneShot und schreibt sie gerahmt auf stdout:
je Bild 8 Byte (Laenge Kopf, Laenge JPEG, big endian), Kopf als JSON, JPEG-Bytes.
Endet nach `dauer` Sekunden oder wenn die Gegenstelle die Leitung schliesst.

    python3 vorleser_tap.py <takt_s> <dauer_s>

Gestartet wird es von experimente/mitschnitt.py auf crackdesk.
"""
import json
import os
import select
import struct
import subprocess
import sys
import time

PFAD = "/tmp/vorleser_cap.jpg"
takt = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
dauer = float(sys.argv[2]) if len(sys.argv) > 2 else 300.0
ARG = json.dumps({"path": PFAD, "method": "DISPLAY", "format": "JPEG",
                  "width": 1920, "height": 1080})


def luna(url, payload, timeout=10.0):
    """Ein luna-send-Aufruf. stdin bleibt offen, bis die Antwort da ist:
    luna-send beendet sich sonst bei stdin-EOF ohne Antwort (auch mit -n 1)."""
    p = subprocess.Popen(["luna-send", "-n", "1", url, payload],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL)
    bereit, _, _ = select.select([p.stdout], [], [], timeout)
    zeile = p.stdout.readline() if bereit else b""
    p.stdin.close()
    try:
        p.wait(timeout=2)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
    return zeile.decode("utf-8", "replace").strip()


def main():
    vorne = luna("luna://com.webos.applicationManager/getForegroundAppInfo", "{}")
    sys.stderr.write(json.dumps({"vordergrund": vorne}) + "\n")
    sys.stderr.flush()
    aus = sys.stdout.buffer
    ende = time.time() + dauer
    n = 0
    while time.time() < ende:
        t0 = time.time()
        antwort = luna("luna://com.webos.service.capture/executeOneShot", ARG)
        t1 = time.time()
        try:
            with open(PFAD, "rb") as f:
                daten = f.read()
            os.remove(PFAD)
        except OSError:
            daten = b""
        with open("/proc/loadavg") as f:
            last = f.read().split()[0]
        kopf = json.dumps({"n": n, "t": round(t0, 3), "ms": round((t1 - t0) * 1000),
                           "last": last, "ok": '"returnValue":true' in antwort}).encode()
        try:
            aus.write(struct.pack(">II", len(kopf), len(daten)))
            aus.write(kopf)
            aus.write(daten)
            aus.flush()
        except BrokenPipeError:
            break
        n += 1
        rest = takt - (time.time() - t0)
        if rest > 0:
            time.sleep(rest)


if __name__ == "__main__":
    main()
