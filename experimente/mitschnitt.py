"""Schneidet am LG C2 im Takt Screenshots mit, fuer den Testkorpus (Issue #2).

Spike der Spec-Phase, kein Anwendungscode. Nur Standardbibliothek.

    python -I experimente/mitschnitt.py --dauer 300 --takt 1

Bilder nach aufnahmen/<stempel>/NNNN.jpg (gitignored), je Bild eine Zeile in
protokoll.jsonl (Dauer des Screenshots, Last auf dem TV). Die Vordergrund-App des TVs
steht in tv_stderr.log.
"""
import argparse
import json
import os
import struct
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# SSH-Ziel des TVs aus der Umgebung oder aus <repo>/.env (Vorlage .env.example)
TV = os.environ.get("VORLESER_TV") or next(
    (z.split("=", 1)[1].split("#")[0].strip() for z in (Path(__file__).resolve().parents[1] / ".env")
     .read_text(encoding="utf-8").splitlines() if z.startswith("VORLESER_TV=")), None)
HIER = Path(__file__).resolve().parent
SSH = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=5"]


def lies(strom, n):
    puffer = b""
    while len(puffer) < n:
        stueck = strom.read(n - len(puffer))
        if not stueck:
            return None
        puffer += stueck
    return puffer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dauer", type=float, default=300.0, help="Sekunden")
    ap.add_argument("--takt", type=float, default=1.0, help="Sekunden je Bild")
    args = ap.parse_args()

    ziel = HIER.parent / "aufnahmen" / datetime.now().strftime("%Y%m%d-%H%M%S")
    ziel.mkdir(parents=True)
    # relativer Pfad: scp hielte "D:" sonst fuer einen Hostnamen
    subprocess.run(["scp", "-q", *SSH, "tv_schnappschuss.py", f"{TV}:/tmp/vorleser_tap.py"],
                   cwd=HIER, check=True)
    print(f"Mitschnitt nach {ziel}, {args.dauer:.0f} s im Takt {args.takt} s", flush=True)

    with open(ziel / "tv_stderr.log", "wb") as fehler, \
            open(ziel / "protokoll.jsonl", "w", encoding="utf-8") as prot:
        p = subprocess.Popen(["ssh", "-T", *SSH, "-o", "ServerAliveInterval=15", TV,
                              f"python3 /tmp/vorleser_tap.py {args.takt} {args.dauer}"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=fehler)
        bilder = 0
        while True:
            rahmen = lies(p.stdout, 8)
            if rahmen is None:
                break
            lk, ld = struct.unpack(">II", rahmen)
            kopf = json.loads(lies(p.stdout, lk))
            daten = lies(p.stdout, ld) if ld else b""
            if daten:
                (ziel / f"{kopf['n']:04d}.jpg").write_bytes(daten)
                bilder += 1
            kopf["bytes"] = ld
            prot.write(json.dumps(kopf) + "\n")
            prot.flush()
            if kopf["n"] % 30 == 0:
                print(f"  Bild {kopf['n']}: {kopf['ms']} ms, TV-Last {kopf['last']}", flush=True)
        p.stdin.close()
        p.wait()

    subprocess.run(["ssh", "-T", *SSH, TV, "rm -f /tmp/vorleser_tap.py /tmp/vorleser_cap.jpg"],
                   stdin=subprocess.DEVNULL, capture_output=True)
    print(f"fertig: {bilder} Bilder in {ziel}", flush=True)
    return 0 if bilder else 1


if __name__ == "__main__":
    sys.exit(main())
