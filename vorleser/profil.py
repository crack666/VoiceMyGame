"""Spielprofile laden, speichern und auf ein Bild anwenden. Format: docs/03-spielprofil.md."""
from __future__ import annotations

import difflib
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

# Mittlere Abweichung (Grauwerte 0-255) zweier Fingerabdruecke, ab der eine Box als neu gilt.
FINGERABDRUCK_SCHWELLE = 4.0
FINGERABDRUCK_GROESSE = (64, 16)


@dataclass
class Merkmal:
    name: str
    rechteck: list[int]
    farbe: list[int]
    toleranz: float = 40
    mindestanteil: float = 0.5


@dataclass
class Bereich:
    name: str
    text: list[int]
    merkmale: list[Merkmal]
    sprecher: list[int] | None = None
    stabil_bilder: int = 1


@dataclass
class Stimmen:
    """Welche Stimme (Datei stimmen/<name>.wav) fuer welche Figur spricht (Issue #18)."""
    standard: str = "mann"
    figuren: dict[str, str] = field(default_factory=dict)  # Name wie im Spiel -> Stimme
    muster: dict[str, str] = field(default_factory=dict)   # Regex auf den Namen -> Stimme, der Reihe nach


@dataclass
class Profil:
    id: str
    name: str
    aufloesung: list[int]
    bereiche: list[Bereich] = field(default_factory=list)
    stimmen: Stimmen | None = None

    @classmethod
    def aus_dict(cls, pid: str, d: dict) -> "Profil":
        bereiche = []
        for b in d.get("bereiche") or []:
            merkmale = [Merkmal(**m) for m in b.get("merkmale") or []]
            if not merkmale:
                raise ValueError(f"Bereich {b.get('name')!r}: mindestens ein Merkmal noetig")
            bereiche.append(Bereich(name=b["name"], text=_rechteck(b["text"]), merkmale=merkmale,
                                    sprecher=_rechteck(b["sprecher"]) if b.get("sprecher") else None,
                                    stabil_bilder=int(b.get("stabil_bilder", 1))))
        if not bereiche:
            raise ValueError("Profil ohne Bereich")
        for b in bereiche:
            for m in b.merkmale:
                m.rechteck = _rechteck(m.rechteck)
                if len(m.farbe) != 3:
                    raise ValueError(f"Merkmal {m.name!r}: farbe braucht drei Werte (RGB)")
        stimmen = None
        if d.get("stimmen"):
            s = d["stimmen"]
            stimmen = Stimmen(standard=str(s.get("standard") or "mann"),
                              figuren={str(k): str(v) for k, v in (s.get("figuren") or {}).items()},
                              muster={str(k): str(v) for k, v in (s.get("muster") or {}).items()})
            for m in stimmen.muster:
                try:
                    re.compile(m)
                except re.error as e:
                    raise ValueError(f"Stimmen-Muster {m!r}: {e}") from None
        return cls(id=pid, name=d.get("name") or pid, aufloesung=list(d.get("aufloesung") or [1920, 1080]),
                   bereiche=bereiche, stimmen=stimmen)

    def als_dict(self) -> dict:
        d = asdict(self)
        d.pop("id")
        for b in d["bereiche"]:
            if b["sprecher"] is None:
                b.pop("sprecher")
            if b["stabil_bilder"] == 1:
                b.pop("stabil_bilder")
        if d["stimmen"] is None:
            d.pop("stimmen")
        return d


def _namensform(name: str) -> str:
    return re.sub(r"[^0-9a-zäöüß]", "", (name or "").lower())


def stimme_fuer(profil: Profil, name: str | None) -> str | None:
    """Stimme fuer den gelesenen Namen: Figur (auch bei kleinen Lesefehlern), dann Muster, dann
    Standard. None, wenn das Profil keine Stimmen festlegt (dann nimmt der Dienst seine Standardstimme)."""
    s = profil.stimmen
    if s is None:
        return None
    form = _namensform(name)
    if not form:
        return s.standard
    formen = {_namensform(k): v for k, v in s.figuren.items()}
    if form in formen:
        return formen[form]
    nah = difflib.get_close_matches(form, list(formen), n=1, cutoff=0.85)
    if nah:
        return formen[nah[0]]
    for muster, stimme in s.muster.items():
        if re.search(muster, name, re.IGNORECASE):
            return stimme
    return s.standard


def _rechteck(r) -> list[int]:
    r = [int(round(float(v))) for v in r]
    if len(r) != 4 or r[2] <= 0 or r[3] <= 0:
        raise ValueError(f"Rechteck braucht [x, y, breite, hoehe] mit Breite und Hoehe > 0: {r}")
    return r


def slug(name: str) -> str:
    s = name.lower().translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}))
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "profil"


class Profilablage:
    """Profile als YAML-Dateien in einem Ordner, eine je Spiel."""

    def __init__(self, ordner: Path):
        self.ordner = Path(ordner)

    def liste(self) -> list[Profil]:
        profile = []
        for p in sorted(self.ordner.glob("*.yaml")):
            try:
                profile.append(self.lade(p.stem))
            except (ValueError, KeyError, TypeError, yaml.YAMLError):
                continue  # kaputtes Profil nicht anbieten; die Web-Oberflaeche zeigt nur gueltige
        return profile

    def lade(self, pid: str) -> Profil:
        pfad = self._pfad(pid)
        return Profil.aus_dict(pid, yaml.safe_load(pfad.read_text(encoding="utf-8")) or {})

    def speichere(self, profil: Profil) -> Path:
        """Schreibt das Profil. Der Kommentarblock am Dateianfang bleibt erhalten, Kommentare
        weiter unten gehen verloren (Git hat sie noch)."""
        pfad = self._pfad(profil.id)
        kopf = []
        if pfad.exists():
            for zeile in pfad.read_text(encoding="utf-8").splitlines():
                if not zeile.startswith("#"):
                    break
                if not zeile.startswith("# Gespeichert ueber die Web-Oberflaeche"):
                    kopf.append(zeile)
        kopf.append(f"# Gespeichert ueber die Web-Oberflaeche am {time.strftime('%d.%m.%Y %H:%M')}.")
        text = yaml.safe_dump(profil.als_dict(), allow_unicode=True, sort_keys=False, default_flow_style=None)
        self.ordner.mkdir(parents=True, exist_ok=True)
        pfad.write_text("\n".join(kopf) + "\n" + text, encoding="utf-8")
        return pfad

    def _pfad(self, pid: str) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", pid):
            raise ValueError(f"ungueltige Profil-ID {pid!r}")
        return self.ordner / f"{pid}.yaml"


# --- Auf ein Bild anwenden (RGB, uint8, HxWx3) ---

def skaliert(rechteck: list[int], profil: Profil, bild: np.ndarray) -> tuple[int, int, int, int]:
    """Rechteck aus Profilkoordinaten in Bildkoordinaten, auf den Bildrand begrenzt."""
    h_bild, w_bild = bild.shape[:2]
    fx, fy = w_bild / profil.aufloesung[0], h_bild / profil.aufloesung[1]
    x, y, w, h = rechteck
    x0, y0 = max(0, int(round(x * fx))), max(0, int(round(y * fy)))
    x1, y1 = min(w_bild, int(round((x + w) * fx))), min(h_bild, int(round((y + h) * fy)))
    return x0, y0, max(0, x1 - x0), max(0, y1 - y0)


def ausschnitt(bild: np.ndarray, rechteck: list[int], profil: Profil) -> np.ndarray:
    x, y, w, h = skaliert(rechteck, profil, bild)
    return bild[y:y + h, x:x + w]


def farbanteil(bild: np.ndarray, rechteck: list[int], profil: Profil, farbe, toleranz: float) -> float:
    """Anteil der Pixel im Rechteck, deren RGB-Abstand zur Farbe hoechstens toleranz ist."""
    teil = ausschnitt(bild, rechteck, profil).astype(np.int32)
    if teil.size == 0:
        return 0.0
    abstand2 = ((teil - np.asarray(farbe, dtype=np.int32)) ** 2).sum(axis=2)
    return float((abstand2 <= toleranz * toleranz).mean())


def merkmale_pruefen(bild: np.ndarray, bereich: Bereich, profil: Profil) -> list[dict]:
    ergebnis = []
    for m in bereich.merkmale:
        anteil = farbanteil(bild, m.rechteck, profil, m.farbe, m.toleranz)
        ergebnis.append({"name": m.name, "anteil": round(anteil, 3), "ok": anteil >= m.mindestanteil})
    return ergebnis


def box_da(bild: np.ndarray, bereich: Bereich, profil: Profil) -> bool:
    return all(m["ok"] for m in merkmale_pruefen(bild, bereich, profil))


def merkmal_vorschlag(bild: np.ndarray, rechteck: list[int], profil: Profil) -> dict:
    """Farbe (Median) eines aufgezogenen Streifens plus Vorschlag fuer Toleranz und Mindestanteil.

    Toleranz 40 hat sich bei Dragon Ball bewaehrt (messungen.md 18:31). Der Mindestanteil liegt
    bei 60 % des jetzt gemessenen Anteils, damit leichte Unschaerfe die Box nicht verliert."""
    teil = ausschnitt(bild, rechteck, profil)
    if teil.size == 0:
        raise ValueError("Rechteck liegt ausserhalb des Bildes")
    farbe = [int(v) for v in np.median(teil.reshape(-1, 3), axis=0)]
    toleranz = 40
    anteil = farbanteil(bild, rechteck, profil, farbe, toleranz)
    return {"farbe": farbe, "toleranz": toleranz, "mindestanteil": round(max(0.3, 0.6 * anteil), 2),
            "anteil_jetzt": round(anteil, 3)}


def merkmal_suchen(bild: np.ndarray, merkmal: Merkmal, profil: Profil, spielraum: int = 30,
                   zeilenanteil: float = 0.5) -> dict:
    """Sucht die Farbe eines Merkmals zeilenweise ober- und unterhalb seines Rechtecks (gleiche
    x-Spanne, +-spielraum px). Fuer den Fall, dass die Box ein paar Pixel gewandert ist (#14).

    Liefert die Zeilen (Profilkoordinaten), in denen mindestens zeilenanteil der Pixel die Farbe
    haben, und einen Vorschlag: ein Rechteck, das diese Zeilen mit 4 px Rand abdeckt, und einen
    Mindestanteil, den die Linie darin sicher erreicht (60 % ihres jetzigen Anteils)."""
    x, y, w, h = merkmal.rechteck
    y0 = max(0, y - spielraum)
    such = [x, y0, w, y - y0 + h + spielraum]
    sx, sy, sw, sh = skaliert(such, profil, bild)
    teil = bild[sy:sy + sh, sx:sx + sw].astype(np.int32)
    if teil.size == 0:
        return {"zeilen": [], "vorschlag": None}
    abstand2 = ((teil - np.asarray(merkmal.farbe, dtype=np.int32)) ** 2).sum(axis=2)
    je_zeile = (abstand2 <= merkmal.toleranz ** 2).mean(axis=1)
    fy = bild.shape[0] / profil.aufloesung[1]
    zeilen = sorted({int(round(sy / fy + i / fy)) for i, s in enumerate(je_zeile) if s >= zeilenanteil})
    if not zeilen:
        return {"zeilen": [], "vorschlag": None}
    vy0, vy1 = max(0, zeilen[0] - 4), zeilen[-1] + 5
    # Das bisherige Rechteck bleibt abgedeckt: Die Box kommt dort ja auch vor.
    vy0, vy1 = min(vy0, y), max(vy1, y + h)
    rechteck = [x, vy0, w, vy1 - vy0]
    anteil = farbanteil(bild, rechteck, profil, merkmal.farbe, merkmal.toleranz)
    return {"zeilen": zeilen, "vorschlag": {"rechteck": rechteck, "anteil_jetzt": round(anteil, 3),
                                            "mindestanteil": round(max(0.1, 0.6 * anteil), 2)}}


def fingerabdruck(bild: np.ndarray, rechteck: list[int], profil: Profil) -> np.ndarray:
    teil = ausschnitt(bild, rechteck, profil)
    grau = Image.fromarray(teil).convert("L").resize(FINGERABDRUCK_GROESSE, Image.BOX)
    return np.asarray(grau, dtype=np.float32)


def abweichung(a: np.ndarray | None, b: np.ndarray | None) -> float:
    if a is None or b is None:
        return float("inf")
    return float(np.abs(a - b).mean())
