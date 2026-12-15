"""Gemeinsame Attrappen. Kein Test spielt Ton am echten TV (TvAttrappe zaehlt nur)."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from vorleser.ablauf import jpeg_zu_rgb  # noqa: E402
from vorleser.profil import Profilablage, ausschnitt  # noqa: E402

TESTDATEN = REPO / "testdaten"


def faelle() -> list[dict]:
    return yaml.safe_load((TESTDATEN / "faelle.yaml").read_text(encoding="utf-8"))


def jpeg(bild: str) -> bytes:
    return (TESTDATEN / bild).read_bytes()


@pytest.fixture(scope="session")
def dragonball():
    return Profilablage(REPO / "profile").lade("dragonball")


@pytest.fixture(scope="session")
def bilder() -> dict[str, np.ndarray]:
    """Alle Testbilder, dekodiert wie im Dienst (jpeg_zu_rgb)."""
    return {f["bild"]: jpeg_zu_rgb(jpeg(f["bild"])) for f in faelle()}


class OcrAttrappe:
    """Liefert den Soll-Text aus faelle.yaml fuer genau den Ausschnitt, der dazu gehoert."""

    def __init__(self, profil, bilder: dict[str, np.ndarray]):
        self.texte = {}
        soll = {f["bild"]: f.get("text") or "" for f in faelle()}
        namen = {f["bild"]: f.get("sprecher") or "" for f in faelle()}
        b = profil.bereiche[0]
        for name, rgb in bilder.items():
            self.texte[self._schluessel(ausschnitt(rgb, b.text, profil))] = soll[name]
            if b.sprecher:
                self.texte[self._schluessel(ausschnitt(rgb, b.sprecher, profil))] = namen[name]
        self.aufrufe = 0

    @staticmethod
    def _schluessel(rgb: np.ndarray) -> str:
        return hashlib.sha1(np.ascontiguousarray(rgb).tobytes()).hexdigest()

    def lies(self, rgb: np.ndarray) -> str:
        self.aufrufe += 1
        return self.texte.get(self._schluessel(rgb), "")


class StimmeAttrappe:
    rate = 24000
    standard = "mann"

    def __init__(self):
        self.texte: list[str] = []
        self.stimmen: list[str | None] = []
        self.namen = ["mann", "frau", "kind", "alt"]
        self.geladen: list[tuple[str, Path]] = []  # (Name, Datei) wie PocketStimme.lade

    def sprich(self, text: str, stimme: str | None = None):
        self.texte.append(text)
        self.stimmen.append(stimme)
        for _ in range(3):
            yield np.zeros(2400, dtype="<i2").tobytes()

    def lade(self, name: str, vorlage: Path):
        if b"kaputt" in Path(vorlage).read_bytes()[-64:]:
            raise RuntimeError("Probe unlesbar")
        self.geladen.append((name, Path(vorlage)))
        if name not in self.namen:
            self.namen.append(name)

    def entferne(self, name: str):
        self.namen.remove(name)


def wav(sekunden: float, rate: int = 24000, kanaele: int = 1, breite: int = 2, anhang: bytes = b"") -> bytes:
    """Eine WAV-Datei mit leisem Ton, fuer Uploads in Tests."""
    import io
    import wave
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(breite)
        w.setframerate(rate)
        n = int(sekunden * rate)
        w.writeframes(np.zeros(n * kanaele * breite, dtype=np.uint8).tobytes() + anhang)
    return puffer.getvalue()


@pytest.fixture
def ocr_attrappe(dragonball, bilder):
    return OcrAttrappe(dragonball, bilder)
