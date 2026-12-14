"""Zeit vom fertigen Text bis zum Ton am TV, und Abbruchzeit (Issue #4).

Spricht mit Pocket-TTS klein (german int8, die gewaehlte Stimme) ueber den TV-Sprachausgang
ptts. "Ton am TV" heisst hier: PulseAudio auf dem TV meldet "Stream started." (pacat -v,
die Wiedergabe laeuft an) plus die Latenz des Sinks ptts, die der TV waehrend der Ansage
nennt. Das TV-Mikrofon taugt nicht als Messgeraet (siehe tv_ton.py). Zeiten des TV werden
ueber den stehenden Kanal auf die lokale Uhr umgerechnet (kleinste Rundlaufzeit zaehlt).

Wege:
  ssh    je Ansage ein neuer SSH-Aufruf mit pacat (README lg-c2-webos)
  kanal  stehender SSH-Kanal zu experimente/tv_ton.py, pacat je Ansage auf dem TV
Jeweils "kalt" (Pause 7 s: ptts ist nach 5 s Leerlauf wieder suspendiert) und "warm"
(Pause 1,5 s). Abbruch: im Kanal nach 2 s Ansage beenden.

ACHTUNG: spielt hoerbar am TV und senkt dabei den TV-Ton ab. Nur nach Bescheid im Chat.

    ~/.venvs/spiel-vorleser-tts/bin/python experimente/tonweg_messen.py
"""
from __future__ import annotations

import json
import os
import queue
import re
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stimmen_vergleich import AUS as STIMMEN_AUS, SAETZE, VORLAGE_TEXT, lade_piper, lade_pocket, miss  # noqa: E402

# SSH-Ziel des TVs aus der Umgebung oder aus <repo>/.env (Vorlage .env.example)
TV = os.environ.get("VORLESER_TV") or next(
    (z.split("=", 1)[1].split("#")[0].strip() for z in (Path(__file__).resolve().parents[1] / ".env")
     .read_text(encoding="utf-8").splitlines() if z.startswith("VORLESER_TV=")), None)
SSH = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", TV]
AUS = STIMMEN_AUS.parent / "tonweg"
RATE, LATENZ_MS = 24000, 200
PACAT = (f"pacat -v --raw --format=s16le --rate={RATE} --channels=1 "
         f"--latency-msec={LATENZ_MS} --device=ptts")


def jetzt():
    return time.monotonic()


class Kanal:
    """Stehender SSH-Kanal zu tv_ton.py; Ereignisse mit Empfangszeit."""

    def __init__(self):
        self.proc = subprocess.Popen(SSH + ["python3 -u /tmp/vl_ton.py"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
        self.ereignisse = queue.Queue()
        self.alle = []
        threading.Thread(target=self._lies, daemon=True).start()
        self.warte("bereit", 15)

    def _lies(self):
        for zeile in iter(self.proc.stdout.readline, b""):
            e = json.loads(zeile)
            e["lokal"] = jetzt()
            self.alle.append(e)
            self.ereignisse.put(e)

    def sende(self, art: bytes, last: bytes = b""):
        self.proc.stdin.write(art + struct.pack(">I", len(last)) + last)
        self.proc.stdin.flush()

    def naechstes(self, bis):
        try:
            return self.ereignisse.get(timeout=max(0.005, bis - jetzt()))
        except queue.Empty:
            return None

    def warte(self, ev, zeit=30.0):
        ende = jetzt() + zeit
        while jetzt() < ende:
            e = self.naechstes(ende)
            if e and e["ev"] == ev:
                return e
        raise TimeoutError(ev)

    def leeren(self):
        while not self.ereignisse.empty():
            self.ereignisse.get_nowait()

    def abgleich(self, n=25):
        """Versatz TV-Uhr minus lokale Uhr, aus dem Ping mit der kleinsten Rundlaufzeit."""
        best = None
        for _ in range(n):
            t1 = jetzt()
            self.sende(b"T")
            e = self.warte("pong", 5)
            rtt = e["lokal"] - t1
            if best is None or rtt < best[0]:
                best = (rtt, e["t"] - (t1 + e["lokal"]) / 2)
            time.sleep(0.02)
        return {"rtt_s": round(best[0], 4), "versatz_s": best[1]}


def pcm(a):
    return (np.clip(np.asarray(a, dtype=np.float32), -1, 1) * 32767 * 0.9).astype("<i2").tobytes()


def stille_vorn(stuecke, schwelle=0.02):
    n = 0
    for s in stuecke:
        idx = np.flatnonzero(np.abs(s) > schwelle)
        if idx.size:
            return round((n + idx[0]) / RATE, 3)
        n += len(s)
    return None


def sink_latenz_ms(text):
    m = re.search(r"Latency:\s*(\d+)\s*usec", text or "")
    return round(int(m.group(1)) / 1000, 1) if m else None


def ansage_kanal(kanal, erzeuge, text, versatz, abbruch_nach=None):
    """Alle Zeiten relativ zum fertigen Text (t_text), in Sekunden."""
    kanal.leeren()
    t_text = jetzt()
    kanal.sende(b"S", json.dumps({"latenz_ms": LATENZ_MS, "rate": RATE, "kanaele": 1}).encode())
    stuecke, t_erstes = [], None
    for s in erzeuge(text):
        s = np.asarray(s, dtype=np.float32)
        kanal.sende(b"D", pcm(s))
        t_erstes = t_erstes or jetzt()
        stuecke.append(s)
    t_fertig = jetzt()
    if not abbruch_nach:
        kanal.sende(b"E")
    lauf = {"weg": "kanal", "erstes_stueck_s": round(t_erstes - t_text, 3),
            "synth_fertig_s": round(t_fertig - t_text, 3), "stille_vorn_s": stille_vorn(stuecke),
            "audio_s": round(sum(len(s) for s in stuecke) / RATE, 2), "pacat": []}
    t_abbruch = t_text + abbruch_nach if abbruch_nach else None
    ende = jetzt() + 60
    while jetzt() < ende:
        bis = min(ende, t_abbruch) if t_abbruch else ende
        e = kanal.naechstes(bis)
        if t_abbruch and jetzt() >= t_abbruch:
            kanal.sende(b"A")
            lauf["abbruch_gesendet_s"] = round(jetzt() - t_text, 3)
            t_abbruch = None
        if not e:
            continue
        rel = round(e["t"] - versatz - t_text, 3)
        if e["ev"] == "pacat":
            lauf["pacat"].append([rel, e["text"]])
            if "Stream started" in e["text"]:
                lauf["gestartet_s"] = rel
                kanal.sende(b"L")
        elif e["ev"] == "sink":
            lauf["sink"] = e["text"]
            lauf["sink_latenz_ms"] = sink_latenz_ms(e["text"])
        elif e["ev"] in ("pacat_start", "erste_daten", "abgebrochen"):
            lauf[e["ev"] + "_s"] = rel
        elif e["ev"] == "pacat_ende":
            lauf["pacat_ende_s"] = rel
            break
    return lauf


def ansage_ssh(kanal, erzeuge, text):
    kanal.leeren()
    t_text = jetzt()
    p = subprocess.Popen(SSH + [PACAT], stdin=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
    zeilen = []

    def lies():
        for z in iter(p.stderr.readline, b""):
            zeilen.append([round(jetzt() - t_text, 3), z.decode("utf-8", "replace").strip()])
    faden = threading.Thread(target=lies, daemon=True)
    faden.start()
    stuecke, t_erstes = [], None
    for s in erzeuge(text):
        s = np.asarray(s, dtype=np.float32)
        p.stdin.write(pcm(s))
        t_erstes = t_erstes or jetzt()
        stuecke.append(s)
    t_fertig = jetzt()
    p.stdin.close()
    lauf = {"weg": "ssh", "erstes_stueck_s": round(t_erstes - t_text, 3),
            "synth_fertig_s": round(t_fertig - t_text, 3), "stille_vorn_s": stille_vorn(stuecke),
            "audio_s": round(sum(len(s) for s in stuecke) / RATE, 2)}
    gefragt = False
    while p.poll() is None:
        if not gefragt and any("Stream started" in z[1] for z in zeilen):
            time.sleep(0.3)
            kanal.sende(b"L")
            gefragt = True
        time.sleep(0.01)
    faden.join(timeout=2)
    lauf["pacat"] = zeilen
    lauf["pacat_ende_s"] = round(jetzt() - t_text, 3)
    gestartet = [z[0] for z in zeilen if "Stream started" in z[1]]
    lauf["gestartet_s"] = gestartet[0] if gestartet else None
    try:
        e = kanal.warte("sink", 3)
        lauf["sink"], lauf["sink_latenz_ms"] = e["text"], sink_latenz_ms(e["text"])
    except TimeoutError:
        pass
    return lauf


def main():
    AUS.mkdir(parents=True, exist_ok=True)
    vorlage = STIMMEN_AUS / "vorlage_thorsten_piper.wav"
    if not vorlage.exists():
        sr, piper = lade_piper()
        sf.write(vorlage, miss(piper, VORLAGE_TEXT)[0], sr)
    sr, erzeuge = lade_pocket(vorlage, "german", True)
    assert sr == RATE, sr
    miss(erzeuge, "Test.")

    hilfe = (Path(__file__).resolve().parent / "tv_ton.py").read_bytes()
    subprocess.run(SSH + ["cat > /tmp/vl_ton.py"], input=hilfe, check=True)
    kanal = Kanal()
    abgleich_vorher = kanal.abgleich()
    versatz = abgleich_vorher["versatz_s"]
    print(f"Abgleich: {abgleich_vorher}", flush=True)

    texte = list(SAETZE.items())
    plan = [("ssh", 7.0), ("ssh", 1.5), ("kanal", 7.0), ("kanal", 1.5),
            ("ssh", 7.0), ("ssh", 1.5), ("kanal", 7.0), ("kanal", 1.5)]
    laeufe = []
    for i, (weg, pause) in enumerate(plan):
        time.sleep(pause)
        key, text = texte[i % len(texte)]
        lauf = (ansage_ssh(kanal, erzeuge, text) if weg == "ssh"
                else ansage_kanal(kanal, erzeuge, text, versatz))
        lauf.update(satz=key, pause_vorher_s=pause)
        laeufe.append(lauf)
        print(f"  {weg:5s} Pause {pause:3.1f}s  {key:15s} gestartet {lauf.get('gestartet_s')}  "
              f"Sink {lauf.get('sink_latenz_ms')} ms", flush=True)
    for pause in (7.0, 1.5):
        time.sleep(pause)
        lauf = ansage_kanal(kanal, erzeuge, SAETZE["alter_mann"], versatz, abbruch_nach=2.0)
        lauf.update(satz="alter_mann", pause_vorher_s=pause, abbruch=True)
        laeufe.append(lauf)
        print(f"  Abbruch, Pause {pause}s: gesendet {lauf.get('abbruch_gesendet_s')}  "
              f"pacat beendet {lauf.get('abgebrochen_s')}  Ende {lauf.get('pacat_ende_s')}", flush=True)

    abgleich_nachher = kanal.abgleich()
    kanal.sende(b"Q")
    subprocess.run(SSH + ["rm -f /tmp/vl_ton.py"], check=True)
    for lauf in laeufe:
        if lauf.get("gestartet_s") is not None and lauf.get("sink_latenz_ms") is not None:
            lauf["ton_am_tv_s"] = round(lauf["gestartet_s"] + lauf["sink_latenz_ms"] / 1000, 3)
        if lauf.get("abbruch"):
            if lauf.get("abgebrochen_s") is not None and lauf.get("abbruch_gesendet_s") is not None:
                lauf["abbruch_bis_pacat_weg_s"] = round(lauf["abgebrochen_s"] - lauf["abbruch_gesendet_s"], 3)

    stempel = time.strftime("%Y%m%d_%H%M")
    ergebnis = {"datum": time.strftime("%Y-%m-%d %H:%M"), "latenz_ms": LATENZ_MS, "rate": RATE,
                "abgleich_vorher": abgleich_vorher, "abgleich_nachher": abgleich_nachher,
                "laeufe": laeufe}
    pfad = AUS / f"ergebnis_{stempel}.json"
    pfad.write_text(json.dumps(ergebnis, indent=2, ensure_ascii=False), encoding="utf-8")
    print("weg    Pause  Satz            erstes  gestartet  Sink-ms  Ton-am-TV  Stille-vorn")
    for l in laeufe:
        print(f"{l['weg']:6s} {l['pause_vorher_s']:4.1f}   {l['satz']:15s} {l['erstes_stueck_s']:6.3f}  "
              f"{l.get('gestartet_s')!s:9s}  {l.get('sink_latenz_ms')!s:7s}  {l.get('ton_am_tv_s')!s:9s}  "
              f"{l.get('stille_vorn_s')}")
    print(f"Abgleich nachher: {abgleich_nachher}")
    print(f"-> {pfad}")


if __name__ == "__main__":
    main()
