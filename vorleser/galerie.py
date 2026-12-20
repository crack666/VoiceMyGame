"""Galerie je Spiel: gespeicherte Screenshots mit der Angabe, welche Box darauf zu sehen ist.

Daran schaerft man ein Profil (Issue #23): Menues, die nicht vorgelesen werden sollen, und
Dialogboxen, die es sollen, liegen nebeneinander, und "Galerie pruefen" zeigt, welche das
Profil falsch einordnet.

Die Galerie liegt in testdaten/<profil-id>/, damit die Bilder zugleich Testfaelle sind:
    testdaten/<id>/galerie.yaml   Liste: bild, erwartet (Name des Bereichs oder null), aufgenommen
    testdaten/<id>/<stempel>.jpg  der Screenshot, unveraendert so, wie der TV ihn liefert
tests/test_galerie.py prueft jedes gespeicherte Profil gegen seine Galerie.
"""
from __future__ import annotations

import io
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

from .profil import Profil, box_da, merkmale_pruefen

BILDNAME = re.compile(r"[0-9]{8}-[0-9]{6}(-[0-9]+)?\.jpg")
PROFIL_ID = re.compile(r"[a-z0-9][a-z0-9-]*")
KOPF = ("# Galerie fuer das Spielprofil, gepflegt ueber die Web-Oberflaeche (Issue #23).\n"
        "# erwartet: Name des Bereichs, dessen Box auf dem Bild zu sehen ist; null = keine Box;\n"
        "# eine Liste, wenn mehrere zugleich zu sehen sind (Dialog plus Antworten).\n")


class Galerie:
    def __init__(self, ordner: Path):
        self.ordner = Path(ordner)
        self._lock = threading.Lock()

    def _ordner(self, pid: str) -> Path:
        if not PROFIL_ID.fullmatch(pid or ""):
            raise ValueError(f"ungueltige Profil-ID {pid!r}")
        return self.ordner / pid

    def bildpfad(self, pid: str, bild: str) -> Path:
        if not BILDNAME.fullmatch(bild or ""):
            raise ValueError(f"ungueltiger Bildname {bild!r}")
        pfad = self._ordner(pid) / bild
        if not pfad.is_file():
            raise FileNotFoundError(bild)
        return pfad

    def liste(self, pid: str) -> list[dict]:
        pfad = self._ordner(pid) / "galerie.yaml"
        if not pfad.exists():
            return []
        return list(yaml.safe_load(pfad.read_text(encoding="utf-8")) or [])

    def _schreibe(self, pid: str, eintraege: list[dict]):
        ordner = self._ordner(pid)
        ordner.mkdir(parents=True, exist_ok=True)
        text = yaml.safe_dump(eintraege, allow_unicode=True, sort_keys=False)
        (ordner / "galerie.yaml").write_text(KOPF + text, encoding="utf-8")

    def speichere(self, pid: str, jpeg: bytes, erwartet: str | list[str] | None, notiz: str = "") -> dict:
        with self._lock:
            ordner = self._ordner(pid)
            ordner.mkdir(parents=True, exist_ok=True)
            stempel = time.strftime("%Y%m%d-%H%M%S")
            name, n = f"{stempel}.jpg", 1
            while (ordner / name).exists():
                n += 1
                name = f"{stempel}-{n}.jpg"
            (ordner / name).write_bytes(jpeg)
            eintrag = {"bild": name, "erwartet": erwartet or None,
                       "aufgenommen": time.strftime("%Y-%m-%d %H:%M:%S")}
            if notiz:
                eintrag["notiz"] = notiz
            self._schreibe(pid, self.liste(pid) + [eintrag])
            return eintrag

    def aendere(self, pid: str, bild: str, erwartet: str | None) -> dict:
        with self._lock:
            self.bildpfad(pid, bild)
            eintraege = self.liste(pid)
            for e in eintraege:
                if e.get("bild") == bild:
                    e["erwartet"] = erwartet or None
                    self._schreibe(pid, eintraege)
                    return e
            raise FileNotFoundError(bild)

    def loesche(self, pid: str, bild: str):
        with self._lock:
            pfad = self.bildpfad(pid, bild)
            self._schreibe(pid, [e for e in self.liste(pid) if e.get("bild") != bild])
            pfad.unlink()

    def vorschau(self, pid: str, bild: str, breite: int = 320) -> bytes:
        with Image.open(self.bildpfad(pid, bild)) as b:
            b = b.convert("RGB")
            b.thumbnail((breite, breite))
            puffer = io.BytesIO()
            b.save(puffer, "JPEG", quality=80)
        return puffer.getvalue()


def galerie_pruefen(profil: Profil, eintraege: list[dict], lade: Callable[[str], np.ndarray]) -> list[dict]:
    """Ordnet jedes Galeriebild mit dem Profil ein. richtig = genau die erwarteten Bereiche haben
    eine Box, alle anderen keine (bei erwartet null also keiner). erwartet: Name oder Liste."""
    ergebnis = []
    for e in eintraege:
        rgb = lade(e["bild"])
        bereiche = []
        for b in profil.bereiche:
            bereiche.append({"name": b.name, "box_da": box_da(rgb, b, profil),
                             "merkmale": merkmale_pruefen(rgb, b, profil)})
        erwartet = e.get("erwartet")
        namen = set(erwartet if isinstance(erwartet, list) else [erwartet] if erwartet else [])
        richtig = all(x["box_da"] == (x["name"] in namen) for x in bereiche)
        if namen - {x["name"] for x in bereiche}:
            richtig = False  # Bereich umbenannt oder geloescht: lieber auffallen als still passen
        ergebnis.append({"bild": e["bild"], "erwartet": erwartet, "richtig": richtig, "bereiche": bereiche})
    return ergebnis
