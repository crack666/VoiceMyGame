"""Stimmproben der Hauptfiguren automatisch aus Episoden der deutschen Synchro ziehen (Issue #19).

Die Proben selbst bleiben lokal (nie ins Repo, #19). Dieses Skript arbeitet nur in einem
Arbeitsordner ausserhalb des Repos und kennt keine Pfade des Menschen; alles kommt als Argument.

Kette, je Schritt ein Unterbefehl, jeder liest die Ausgabe des vorigen aus dem Arbeitsordner:

  0. (von Hand) Deutsche Tonspur und deutsche Untertitel je Folge holen und Dialog abtrennen:
       ffmpeg -i folge.mkv -map 0:a:m:language:ger -ac 2 -ar 44100 roh/folge.wav
       ffmpeg -i folge.mkv -map 0:s:<n> subs/folge.srt
       dialogue-extract roh/*.wav -o dialog --quality max --also-instrumental   (GPU-Tor!)
       ohne GPU: --profile cpu --quality high, etwa 8 min je 23-min-Folge (21.12.2026)
  1. transkribieren  Whisper ueber LiteLLM (Pool `whisper`, Wortzeiten). GPU: das Tor fragt
                     LiteLLM selbst, bei zuem Tor kommt HTTP 500 „GPU belegt“. Fehlt das
                     Transkript einer Folge, nimmt Schritt 2 ihre Untertitel.
  2. aeusserungen    Woerter an Pausen (oder Untertitelzeilen) zu Aeusserungen gruppieren, je
                     Aeusserung Merkmale (Pegel, Grundfrequenz, Musik darunter) und ein
                     TitaNet-Embedding (WSL, Jarvis-venv, auf der CPU).
  3. cluster         Sprecher ueber alle Folgen clustern und je Cluster Text, Anreden und
                     Tonlage ausgeben, damit sich die Figuren zuordnen lassen.
  4. schneiden       je Figur (Cluster-Nummern als Argument) die besten durchgehenden Takes
                     von 8-15 s schneiden: WAV 24 kHz mono 16 bit wie der Upload der Web-Seite.
  5. pruefen         Proben (oder mit Pocket erzeugte Testsaetze <figur>_*.wav) in 1,5-s-Fenstern
                     gegen die Sprecher-Mitten halten: spricht durchgehend die richtige Figur?
                     Pegel, Laenge und Stillenanteil kommen mit.

Laufen lassen mit einem Python, das numpy, scipy, soundfile, librosa und scikit-learn hat (etwa
das venv von dialogue-extract), aus dem Repo-Wurzelordner:
  python experimente/stimmproben_aus_folgen.py <unterbefehl> <arbeitsordner> [...]
Fuer aeusserungen und pruefen TITANET_SKRIPT und JARVIS_REPO als WSL-Pfade setzen; aus Git-Bash
dazu MSYS2_ENV_CONV_EXCL='*', sonst macht MSYS aus /mnt/d einen Windows-Pfad.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np

LITELLM = os.environ.get("LITELLM_URL", "http://127.0.0.1:4000/v1")
# TitaNet laeuft in WSL in einer NeMo-Umgebung (Jarvis, speaker_recognizer), mit dem Skript
# scripts/titanet_embed.py aus dialogue-extract. Pfade in WSL-Form, aus der Umgebung:
TITANET_SKRIPT = os.environ.get("TITANET_SKRIPT", "")   # .../dialogue-extract/scripts/titanet_embed.py
JARVIS_REPO = os.environ.get("JARVIS_REPO", "")         # Repo mit dem Paket speaker_recognizer
JARVIS_PY = os.environ.get("JARVIS_PY", "~/.venvs/jarvis/bin/python")

PAUSE_IMMER = 0.7      # ab dieser Luecke zwischen Woertern beginnt eine neue Aeusserung
PAUSE_SATZ = 0.3       # nach Satzende reicht diese Luecke
MIN_EMB_S = 1.0        # kuerzere Aeusserungen sind fuer Embeddings zu unsicher
SR_EMB = 16000


# ---------- Hilfen ----------

def schluessel() -> str | None:
    if os.environ.get("LITELLM_MASTER_KEY"):
        return os.environ["LITELLM_MASTER_KEY"].strip()
    p = Path.home() / ".config" / "litellm" / "master_key"
    return p.read_text(encoding="utf-8").strip() if p.is_file() else None


def lies_mono(pfad: Path, sr: int) -> np.ndarray:
    """Beliebige Audiodatei als float32 mono mit sr, ueber ffmpeg."""
    roh = subprocess.run(["ffmpeg", "-v", "error", "-i", str(pfad), "-ac", "1", "-ar", str(sr),
                          "-f", "f32le", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(roh, dtype="<f4").copy()


def schreib_wav(pfad: Path, x: np.ndarray, sr: int):
    import soundfile as sf
    pfad.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(pfad), np.clip(x, -1, 1), sr, subtype="PCM_16")


def db(x: float) -> float:
    return float(20 * np.log10(max(x, 1e-9)))


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x)))) if x.size else 0.0


def folgen(arbeit: Path) -> list[str]:
    return sorted(p.name[: -len("_dialogue.flac")] for p in (arbeit / "dialog").glob("*_dialogue.flac"))


# ---------- 1. Transkription ----------

def multipart(felder: list[tuple[str, str]], datei: tuple[str, str, bytes]) -> tuple[bytes, str]:
    grenze = uuid.uuid4().hex
    teile = []
    for k, v in felder:
        teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    name, typ, daten = datei
    teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                 f"Content-Type: {typ}\r\n\r\n".encode() + daten + b"\r\n")
    teile.append(f"--{grenze}--\r\n".encode())
    return b"".join(teile), f"multipart/form-data; boundary={grenze}"


def transkribieren(arbeit: Path):
    (arbeit / "text").mkdir(exist_ok=True)
    for folge in folgen(arbeit):
        ziel = arbeit / "text" / f"{folge}.json"
        if ziel.exists():
            print(f"{folge}: schon da")
            continue
        with tempfile.TemporaryDirectory() as tmp:
            mp3 = Path(tmp) / f"{folge}.mp3"
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(arbeit / "dialog" / f"{folge}_dialogue.flac"),
                            "-ac", "1", "-ar", "16000", "-b:a", "64k", str(mp3)], check=True)
            body, typ = multipart([("model", "whisper"), ("language", "de"),
                                   ("response_format", "verbose_json"),
                                   ("timestamp_granularities[]", "word"),
                                   ("timestamp_granularities[]", "segment")],
                                  (mp3.name, "audio/mpeg", mp3.read_bytes()))
        kopf = {"Content-Type": typ}
        if schluessel():
            kopf["Authorization"] = f"Bearer {schluessel()}"
        try:
            with urlopen(Request(f"{LITELLM}/audio/transcriptions", data=body, headers=kopf), timeout=600) as r:
                daten = json.loads(r.read())
        except HTTPError as e:
            sys.exit(f"{folge}: HTTP {e.code}: {e.read()[:300]!r}")
        ziel.write_text(json.dumps(daten, ensure_ascii=False), encoding="utf-8")
        print(f"{folge}: {len(daten.get('words') or [])} Woerter")


# ---------- 2. Aeusserungen ----------

def woerter(daten: dict) -> list[dict]:
    w = daten.get("words")
    if not w:
        w = [x for s in daten.get("segments", []) for x in (s.get("words") or [])]
    return [{"w": x["word"].strip(), "s": float(x["start"]), "e": float(x["end"])} for x in w if x["word"].strip()]


def gruppieren(ws: list[dict]) -> list[dict]:
    aus, akt = [], []
    for w in ws:
        if akt:
            luecke = w["s"] - akt[-1]["e"]
            satzende = re.search(r"[.!?…]$", akt[-1]["w"]) is not None
            if luecke >= PAUSE_IMMER or (satzende and luecke >= PAUSE_SATZ):
                aus.append(akt)
                akt = []
        akt.append(w)
    if akt:
        aus.append(akt)
    return [{"s": g[0]["s"], "e": g[-1]["e"], "text": " ".join(x["w"] for x in g), "n": len(g)} for g in aus]


def f0_median(x: np.ndarray, sr: int) -> float | None:
    import librosa
    if x.size < sr * 0.5:
        return None
    f0, stimmhaft, _ = librosa.pyin(x, fmin=70, fmax=600, sr=sr, frame_length=1024)
    f0 = f0[stimmhaft & np.isfinite(f0)]
    return float(np.median(f0)) if f0.size >= 5 else None


def titanet(dateien: list[Path]) -> list[list[float] | None]:
    if not TITANET_SKRIPT or not JARVIS_REPO:
        sys.exit("TITANET_SKRIPT und JARVIS_REPO setzen (WSL-Pfade, siehe Kopf des Skripts)")

    def wsl(p: Path) -> str:
        s = str(p.resolve()).replace("\\", "/")
        return f"/mnt/{s[0].lower()}{s[2:]}" if s[1] == ":" else s
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, dir=dateien[0].parent) as f:
        json.dump({"files": [wsl(p) for p in dateien]}, f)
        liste = Path(f.name)
    try:
        # CPU: TitaNet ist klein, und so braucht der Schritt das GPU-Tor nicht
        befehl = (f"CUDA_VISIBLE_DEVICES= PYTHONPATH={JARVIS_REPO} {JARVIS_PY} {TITANET_SKRIPT} "
                  f"--input-json {wsl(liste)}")
        aus = subprocess.run(["wsl", "-e", "bash", "-lc", befehl], capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
    finally:
        liste.unlink(missing_ok=True)
    zeile = next((z for z in reversed(aus.stdout.splitlines()) if z.startswith('{"ok"')), None)
    if not zeile:
        sys.exit(f"TitaNet ohne Ergebnis: {aus.stderr[-800:]}")
    daten = json.loads(zeile)
    if not daten.get("ok"):
        sys.exit(f"TitaNet: {daten.get('error')}")
    return daten["embeddings"]


def srt_zeilen(pfad: Path) -> list[dict]:
    """Untertitel als Ersatz, solange Whisper nicht laufen kann (GPU-Tor zu). Die Synchro ist auf die
    Lippen gelegt, die Zeiten passen darum ungefaehr; der Text ist die Uebersetzung, nicht die Synchro."""
    aus = []
    zeit = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+) --> (\d+):(\d+):(\d+)[,.](\d+)")
    for block in re.split(r"\n\s*\n", pfad.read_text(encoding="utf-8", errors="replace")):
        zeilen = block.strip().splitlines()
        m = next((zeit.search(z) for z in zeilen if zeit.search(z)), None)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        text = " ".join(z for z in zeilen if not zeit.search(z) and not z.strip().isdigit()).strip()
        if text:
            aus.append({"s": s, "e": e, "text": re.sub(r"<[^>]+>", "", text), "n": len(text.split())})
    return aus


def aeusserungen(arbeit: Path):
    alle = []
    for folge in folgen(arbeit):
        text = arbeit / "text" / f"{folge}.json"
        if text.exists():
            gruppen = gruppieren(woerter(json.loads(text.read_text(encoding="utf-8"))))
            quelle = "whisper"
        else:
            gruppen = srt_zeilen(arbeit / "subs" / f"{folge}.srt")
            quelle = "untertitel"
        print(f"{folge}: Text aus {quelle}")
        dialog = lies_mono(arbeit / "dialog" / f"{folge}_dialogue.flac", SR_EMB)
        instr_pfad = arbeit / "dialog" / f"{folge}_instrumental.flac"
        instr = lies_mono(instr_pfad, SR_EMB) if instr_pfad.exists() else None
        for i, a in enumerate(gruppen):
            a["quelle"] = quelle
            a.update(folge=folge, id=f"{folge}#{i:04d}")
            x = dialog[int(a["s"] * SR_EMB): int(a["e"] * SR_EMB)]
            a["dauer"] = round(a["e"] - a["s"], 2)
            a["pegel_db"] = round(db(rms(x)), 1)
            if instr is not None:
                m = instr[int(a["s"] * SR_EMB): int(a["e"] * SR_EMB)]
                a["musik_db"] = round(db(rms(m)) - db(rms(x)), 1)  # Musik relativ zur Stimme
            if a["dauer"] >= MIN_EMB_S and x.size >= 0.9 * a["dauer"] * SR_EMB:
                a["f0"] = f0_median(x, SR_EMB)
                p = arbeit / "emb" / f"{a['id'].replace('#', '_')}.wav"
                schreib_wav(p, x, SR_EMB)
                a["datei"] = str(p)
            alle.append(a)
        print(f"{folge}: {sum(1 for a in alle if a['folge'] == folge)} Aeusserungen")
    mit = [a for a in alle if "datei" in a]
    print(f"TitaNet fuer {len(mit)} Aeusserungen (CPU) ...")
    for a, e in zip(mit, titanet([Path(a["datei"]) for a in mit])):
        a["emb"] = e
    (arbeit / "aeusserungen.json").write_text(json.dumps(alle, ensure_ascii=False), encoding="utf-8")


# ---------- 3. Cluster ----------

ANREDEN = ["goku", "kakarott", "papa", "vegeta", "gohan", "piccolo", "krillin", "kuririn", "freezer",
           "bulma", "raditz", "nappa", "yamchu", "tenshinhan", "chaozu", "kaio", "dodoria", "zarbon",
           "muten", "roshi", "chichi", "mama", "dende", "nail", "son"]


def laden(arbeit: Path) -> list[dict]:
    return json.loads((arbeit / "aeusserungen.json").read_text(encoding="utf-8"))


def clustern(alle: list[dict], schwelle: float) -> np.ndarray:
    from sklearn.cluster import AgglomerativeClustering
    mit = [a for a in alle if a.get("emb")]
    X = np.array([a["emb"] for a in mit], dtype=np.float32)
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    lab = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                  distance_threshold=schwelle).fit_predict(X)
    # nach Gesamtdauer sortieren: Cluster 0 ist der mit der meisten Sprache
    dauer = {c: sum(a["dauer"] for a, k in zip(mit, lab) if k == c) for c in set(lab)}
    rang = {c: i for i, c in enumerate(sorted(dauer, key=dauer.get, reverse=True))}
    for a, k in zip(mit, lab):
        a["cluster"] = rang[k]
    return X


def cluster(arbeit: Path, schwelle: float, zeigen: int):
    alle = laden(arbeit)
    clustern(alle, schwelle)
    nach_zeit = sorted(alle, key=lambda a: (a["folge"], a["s"]))
    # Anreden: ein Name in einer Aeusserung meint meist den Sprecher der Nachbaraeusserung
    angeredet: dict[int, dict[str, int]] = {}
    selbst: dict[int, dict[str, int]] = {}
    for i, a in enumerate(nach_zeit):
        namen = [n for n in ANREDEN if re.search(rf"\b{n}\b", a["text"].lower())]
        for n in namen:
            if a.get("cluster") is not None:
                selbst.setdefault(a["cluster"], {}).setdefault(n, 0)
                selbst[a["cluster"]][n] += 1
            for j in (i - 1, i + 1):
                if 0 <= j < len(nach_zeit) and nach_zeit[j]["folge"] == a["folge"]:
                    b = nach_zeit[j]
                    if b.get("cluster") is not None and b.get("cluster") != a.get("cluster"):
                        angeredet.setdefault(b["cluster"], {}).setdefault(n, 0)
                        angeredet[b["cluster"]][n] += 1
    cl = sorted({a["cluster"] for a in alle if "cluster" in a})
    bericht = []
    for c in cl[:zeigen]:
        g = [a for a in alle if a.get("cluster") == c]
        f0 = [a["f0"] for a in g if a.get("f0")]
        je_folge = {}
        for a in g:
            je_folge[a["folge"]] = round(je_folge.get(a["folge"], 0) + a["dauer"], 1)
        z = {"cluster": c, "aeusserungen": len(g), "sekunden": round(sum(a["dauer"] for a in g), 1),
             "f0_median": round(float(np.median(f0)), 0) if f0 else None, "je_folge": je_folge,
             "angeredet_als": dict(sorted(angeredet.get(c, {}).items(), key=lambda kv: -kv[1])[:6]),
             "sagt_namen": dict(sorted(selbst.get(c, {}).items(), key=lambda kv: -kv[1])[:6]),
             "beispiele": [f"{a['id']} {a['s']:.1f}s: {a['text']}" for a in sorted(g, key=lambda a: -a['dauer'])[:8]]}
        bericht.append(z)
        print(json.dumps(z, ensure_ascii=False, indent=1))
    (arbeit / f"cluster_{schwelle}.json").write_text(json.dumps(bericht, ensure_ascii=False, indent=1),
                                                     encoding="utf-8")


# ---------- 4. Schneiden ----------

def kandidaten(alle: list[dict], c: int, min_s: float, max_s: float, max_luecke: float) -> list[dict]:
    """Laeufe aufeinanderfolgender Aeusserungen desselben Clusters, ohne fremde dazwischen."""
    aus = []
    for folge in sorted({a["folge"] for a in alle}):
        seq = sorted((a for a in alle if a["folge"] == folge), key=lambda a: a["s"])
        i = 0
        while i < len(seq):
            if seq[i].get("cluster") != c:
                i += 1
                continue
            j = i
            while (j + 1 < len(seq) and seq[j + 1].get("cluster") == c
                   and seq[j + 1]["s"] - seq[j]["e"] <= max_luecke
                   and seq[j + 1]["e"] - seq[i]["s"] <= max_s):
                j += 1
            lauf = seq[i: j + 1]
            dauer = lauf[-1]["e"] - lauf[0]["s"]
            if dauer >= min_s:
                vor = seq[i - 1]["e"] if i > 0 else 0.0
                nach = seq[j + 1]["s"] if j + 1 < len(seq) else lauf[-1]["e"] + 1.0
                aus.append({"folge": folge, "teile": lauf, "s": lauf[0]["s"], "e": lauf[-1]["e"],
                            "dauer": round(dauer, 2), "vor": vor, "nach": nach})
            i = j + 1
    return aus


def bewerten(k: dict, X_zentrum: np.ndarray, pegel_median: float, f0_median: float | None) -> float:
    """Kleiner ist besser: Musik darunter, Schreien, Abstand zur Sprecher-Mitte, Laenge weg von 11 s."""
    t = k["teile"]
    musik = max((a.get("musik_db", -40) for a in t), default=-40)
    pegel = np.mean([a["pegel_db"] for a in t])
    f0 = [a["f0"] for a in t if a.get("f0")]
    nahe = [float(np.dot(np.array(a["emb"]) / np.linalg.norm(a["emb"]), X_zentrum)) for a in t if a.get("emb")]
    k.update(musik_db=round(musik, 1), pegel_db=round(float(pegel), 1),
             f0=round(float(np.median(f0)), 0) if f0 else None,
             naehe_min=round(min(nahe), 3) if nahe else 0.0)
    strafe = max(0.0, musik + 25) * 0.5                   # Musik naeher als -25 dB an der Stimme
    strafe += max(0.0, pegel - pegel_median - 2) * 1.0    # lauter als ueblich: Schreien
    if f0 and f0_median:
        strafe += max(0.0, np.median(f0) / f0_median - 1.25) * 20   # hoch gepresst
    strafe += (1 - k["naehe_min"]) * 20                   # ein Teil klingt nach jemand anderem
    strafe += abs(k["dauer"] - 11) * 0.3
    return round(float(strafe), 2)


def stille_suchen(x: np.ndarray, sr: int, t: float, grenze: float, rueckwaerts: bool) -> float:
    """Von t aus bis zur Grenze die erste Stelle suchen, an der 0,15 s lang Stille ist (unter -45 dBFS),
    und ihre Mitte zurueckgeben. Ohne Fund: die Grenze, hoechstens aber 0,1/0,3 s neben t."""
    schritt, fenster = int(0.01 * sr), int(0.15 * sr)
    i, ende = int(t * sr), int(grenze * sr)
    richtung = -1 if rueckwaerts else 1
    while (i - fenster >= ende) if rueckwaerts else (i + fenster <= ende):
        stueck = x[i - fenster: i] if rueckwaerts else x[i: i + fenster]
        if stueck.size and db(rms(stueck)) < -45:
            return (i - fenster / 2 * (1 if rueckwaerts else -1)) / sr
        i += richtung * schritt
    return max(grenze, t - 0.1) if rueckwaerts else min(grenze, t + 0.3)


def schneiden(arbeit: Path, schwelle: float, figuren: list[str], ziel: Path, min_s: float, max_s: float):
    alle = laden(arbeit)
    clustern(alle, schwelle)
    ziel.mkdir(parents=True, exist_ok=True)
    protokoll = {}
    for eintrag in figuren:
        name, nummern = eintrag.split("=")
        cs = [int(n) for n in nummern.split("+")]
        for a in alle:  # mehrere Cluster einer Figur zusammenlegen
            if a.get("cluster") in cs:
                a["cluster"] = cs[0]
        g = [a for a in alle if a.get("cluster") == cs[0] and a.get("emb")]
        Z = np.mean([np.array(a["emb"]) / np.linalg.norm(a["emb"]) for a in g], axis=0)
        Z /= np.linalg.norm(Z)
        pegel_median = float(np.median([a["pegel_db"] for a in g]))
        f0s = [a["f0"] for a in g if a.get("f0")]
        f0_med = float(np.median(f0s)) if f0s else None
        ks = kandidaten(alle, cs[0], min_s, max_s, max_luecke=1.0)
        for k in ks:
            k["strafe"] = bewerten(k, Z, pegel_median, f0_med)
        ks.sort(key=lambda k: k["strafe"])
        if not ks:
            print(f"{name}: kein Lauf von {min_s}-{max_s} s")
            continue
        for rang, k in enumerate(ks[:3]):
            sr = 24000
            x = lies_mono(arbeit / "dialog" / f"{k['folge']}_dialogue.flac", sr)
            # Raender an die naechste Stille legen (Plosive am Wortende bleiben dran), aber nie
            # in die Nachbaraeusserung hinein
            s = stille_suchen(x, sr, k["s"], max(k["vor"], k["s"] - 0.5), rueckwaerts=True)
            e = stille_suchen(x, sr, k["e"], min(k["nach"], k["e"] + 0.8), rueckwaerts=False)
            y = x[int(s * sr): int(e * sr)].astype(np.float64)
            y *= 10 ** ((-20 - db(rms(y))) / 20)                # Sprache auf -20 dBFS RMS
            spitze = np.max(np.abs(y))
            if spitze > 0.9:
                y *= 0.9 / spitze                                 # wie der Upload der Web-Seite
            datei = ziel / f"{name}{'' if rang == 0 else f'_alt{rang}'}.wav"
            schreib_wav(datei, y.astype(np.float32), sr)
            protokoll.setdefault(name, []).append({
                "datei": datei.name, "folge": k["folge"], "ab": round(s, 2), "bis": round(e, 2),
                "dauer": round(e - s, 2), "strafe": k["strafe"], "musik_db": k["musik_db"],
                "pegel_db": k["pegel_db"], "f0": k["f0"], "naehe_min": k["naehe_min"],
                "text": " ".join(a["text"] for a in k["teile"])})
        print(json.dumps({name: protokoll[name]}, ensure_ascii=False, indent=1))
    (ziel / "proben.json").write_text(json.dumps(protokoll, ensure_ascii=False, indent=1), encoding="utf-8")


def pruefen(arbeit: Path, schwelle: float, figuren: list[str], ordner: Path):
    """Jede Probe <figur>*.wav im Ordner technisch pruefen und mit TitaNet in 1,5-s-Fenstern gegen
    die Mitte jeder Figur halten: Spricht durchgehend nur diese eine Figur?"""
    import soundfile as sf
    alle = laden(arbeit)
    clustern(alle, schwelle)
    mitten = {}
    for eintrag in figuren:
        name, nummern = eintrag.split("=")
        cs = {int(n) for n in nummern.split("+")}
        E = np.array([a["emb"] for a in alle if a.get("cluster") in cs], dtype=np.float64)
        E /= np.linalg.norm(E, axis=1, keepdims=True)
        z = E.mean(axis=0)
        mitten[name] = z / np.linalg.norm(z)
    proben = sorted(p for p in ordner.glob("*.wav") if p.stem.split("_")[0] in mitten)
    fenster, info = [], []
    tmp = arbeit / "emb" / "pruefen"
    for p in proben:
        x, sr = sf.read(str(p), dtype="float32")
        frames = [db(rms(x[i: i + int(0.05 * sr)])) for i in range(0, len(x), int(0.05 * sr))]
        info.append({"datei": p.name, "sr": sr, "kanaele": 1 if x.ndim == 1 else x.shape[1],
                     "sekunden": round(len(x) / sr, 2), "rms_db": round(db(rms(x)), 1),
                     "spitze": round(float(np.max(np.abs(x))), 3),
                     "stille_anteil": round(float(np.mean(np.array(frames) < -45)), 2)})
        y = lies_mono(p, SR_EMB)
        for k, s in enumerate(np.arange(0, len(y) / SR_EMB - 1.5 + 1e-6, 0.75)):
            stueck = y[int(s * SR_EMB): int((s + 1.5) * SR_EMB)]
            if db(rms(stueck)) < -40:
                continue  # Pause, sagt nichts ueber den Sprecher
            f = tmp / f"{p.stem}_{k:03d}.wav"
            schreib_wav(f, stueck, SR_EMB)
            fenster.append((p.name, round(float(s), 2), f))
    embs = titanet([f for _, _, f in fenster])
    namen = list(mitten)
    M = np.array([mitten[n] for n in namen])
    for i in info:
        figur = i["datei"].split("_")[0].removesuffix(".wav")
        sims = []
        for (d, s, _), e in zip(fenster, embs):
            if d == i["datei"] and e:
                v = np.array(e) / np.linalg.norm(e)
                sims.append((s, M @ v))
        beste = [namen[int(np.argmax(v))] for _, v in sims]
        eigen = [float(v[namen.index(figur)]) for _, v in sims]
        i.update(fenster=len(sims), anteil_figur=round(beste.count(figur) / max(1, len(beste)), 2),
                 aehnlichkeit_min=round(min(eigen), 3) if eigen else None,
                 aehnlichkeit_median=round(float(np.median(eigen)), 3) if eigen else None,
                 fremde=sorted({(s, b) for (s, _), b in zip(sims, beste) if b != figur}))
        print(json.dumps(i, ensure_ascii=False))
    (ordner / "pruefung.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    for n in ("transkribieren", "aeusserungen", "cluster", "schneiden", "pruefen"):
        p = sub.add_parser(n)
        p.add_argument("arbeit", type=Path)
        if n in ("cluster", "schneiden", "pruefen"):
            p.add_argument("--schwelle", type=float, default=0.6, help="Cosinus-Abstand fuers Clustern")
        if n == "cluster":
            p.add_argument("--zeigen", type=int, default=12)
        if n in ("schneiden", "pruefen"):
            p.add_argument("figuren", nargs="+", help="name=cluster[+cluster], etwa goku=0 vegeta=3+7")
            p.add_argument("--ziel", type=Path, required=True)
        if n == "schneiden":
            p.add_argument("--min", type=float, default=8.0)
            p.add_argument("--max", type=float, default=15.0)
    a = ap.parse_args()
    if a.befehl == "transkribieren":
        transkribieren(a.arbeit)
    elif a.befehl == "aeusserungen":
        aeusserungen(a.arbeit)
    elif a.befehl == "cluster":
        cluster(a.arbeit, a.schwelle, a.zeigen)
    elif a.befehl == "schneiden":
        schneiden(a.arbeit, a.schwelle, a.figuren, a.ziel, a.min, a.max)
    else:
        pruefen(a.arbeit, a.schwelle, a.figuren, a.ziel)


if __name__ == "__main__":
    main()
