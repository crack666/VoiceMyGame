"""Spielprofile laden, speichern und auf ein Bild anwenden. Format: docs/03-spielprofil.md."""
from __future__ import annotations

import difflib
import json
import logging
import math
import re
import threading
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

from .klang import LAUTSTAERKE, TEMPO

log = logging.getLogger(__name__)

# Mittlere Abweichung (Grauwerte 0-255) zweier Fingerabdruecke, ab der eine Box als neu gilt.
FINGERABDRUCK_SCHWELLE = 4.0
FINGERABDRUCK_GROESSE = (64, 16)
# Zusaetzlich neu, wenn so viele Zellen um mehr als ZELLE_STARK abweichen: Getippte Buchstaben und
# kurze Meldungen aendern nur wenige Zellen, der Mittelwert bleibt unter 4 (Pokemon, #35). Gemessen
# 15.12.2026 an allen Mitschnitten: gleicher Text hoechstens 2 solche Zellen, sobald der Mittelwert
# unter 4 liegt; anderer Text bei Pokemon mindestens 10, bei Dragon Ball und Zelda ueber 60.
FINGERABDRUCK_ZELLE_STARK = 35.0
FINGERABDRUCK_ZELLEN = 5


ARTEN = ("farbe", "kante")
# Unter dieser Helligkeit (0-255) zaehlt eine Spalte nicht als Kante: Schwarz geteilt durch Schwarz
# ist kein Abdunkeln, sonst gaelte ein schwarzer Ladebildschirm als Box.
KANTE_MIN_HELL = 20


@dataclass
class Merkmal:
    """art farbe: Anteil der Pixel nahe einer Farbe. art kante: Anteil der Spalten, in denen die
    dunkle Haelfte des Rechtecks hoechstens faktor mal so hell ist wie die andere. Die Kante
    findet halb durchsichtige Boxen, deren Farbe vom Hintergrund abhaengt (Zelda TotK, #22)."""
    name: str
    rechteck: list[int]
    farbe: list[int] | None = None
    toleranz: float = 40
    mindestanteil: float = 0.5
    # Ausschluss-Merkmal: Ist es da, gilt die Box als NICHT da. Fuer Menues, deren Felder
    # dieselbe Farbe haben wie die Dialogbox (Zelda TotK, Issue #22).
    ausschluss: bool = False
    art: str = "farbe"
    dunkel: str = "unten"   # nur kante: welche Haelfte des Rechtecks innen in der Box liegt
    faktor: float = 0.8     # nur kante


@dataclass
class Auswahl:
    """Antwortliste, deren gewaehlter Eintrag hell umrahmt ist (Zelda, Issue #25). Gesucht werden
    zwei helle Zeilen im Abstand hoehe; gelesen wird nur dazwischen, in der x-Spanne von text."""
    spalte: list[int]       # Suchstreifen [x, y, breite, hoehe] ueber den Rahmen, ohne Text darin
    hoehe: int              # Abstand Ober- zu Unterrand des gewaehlten Eintrags
    hell: float = 140       # Mindesthelligkeit (Median der Zeile im Streifen) einer Rahmenlinie
    innen: float = 90       # hoechstens so hell ist der Eintrag direkt innen am Rahmen
    spiel: int = 4          # erlaubte Abweichung vom Abstand hoehe


@dataclass
class Bereich:
    name: str
    text: list[int]
    merkmale: list[Merkmal]
    sprecher: list[int] | None = None
    stabil_bilder: int = 1
    auswahl: Auswahl | None = None
    # Der Name steht vorn im Text, mit Doppelpunkt („Lukas: Hey …“, Pokémon Let's Go, #35).
    # Er wird abgetrennt: nie vorgelesen, aber wie sprecher fuer die Stimme genommen.
    sprecher_im_text: bool = False
    # Nur Pixel vergleichen, deren hellster Farbkanal mindestens so hell ist, also die Schrift,
    # auch farbige Woerter.
    # Fuer halb durchsichtige Kaesten, hinter denen sich das Bild bewegt (Ocarina, #40).
    schrift_ab: float | None = None


@dataclass
class Stimmen:
    """Welche Stimme (Datei stimmen/<name>.wav) fuer welche Figur spricht (Issue #18)."""
    standard: str | None = "mann"  # None: die Standardstimme des Dienstes (nur aus mit_zuordnung)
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
            auswahl = Auswahl(**b["auswahl"]) if b.get("auswahl") else None
            if auswahl is not None:
                auswahl.spalte = _rechteck(auswahl.spalte)
                if auswahl.hoehe < 8 or auswahl.spiel < 0:
                    raise ValueError(f"Bereich {b.get('name')!r}: auswahl.hoehe mindestens 8")
            # Eine Auswahl erkennt sich selbst am Rahmen, dort genuegen Ausschluesse.
            if auswahl is None and not any(not m.ausschluss for m in merkmale):
                raise ValueError(f"Bereich {b.get('name')!r}: mindestens ein Merkmal noetig, "
                                 "das kein Ausschluss ist")
            bereiche.append(Bereich(name=b["name"], text=_rechteck(b["text"]), merkmale=merkmale,
                                    sprecher=_rechteck(b["sprecher"]) if b.get("sprecher") else None,
                                    stabil_bilder=int(b.get("stabil_bilder", 1)), auswahl=auswahl,
                                    sprecher_im_text=bool(b.get("sprecher_im_text", False)),
                                    schrift_ab=float(b["schrift_ab"]) if b.get("schrift_ab") else None))
        if not bereiche:
            raise ValueError("Profil ohne Bereich")
        aufloesung = list(d.get("aufloesung") or [1920, 1080])
        if len(aufloesung) != 2 or min(_zahl(v, "aufloesung") for v in aufloesung) < 1:
            raise ValueError(f"aufloesung braucht Breite und Hoehe: {aufloesung}")
        for b in bereiche:
            for m in b.merkmale:
                m.rechteck = _rechteck(m.rechteck)
                for feld in ("toleranz", "mindestanteil", "faktor"):
                    _zahl(getattr(m, feld), f"Merkmal {m.name!r}: {feld}")
                for v in m.farbe or []:
                    _zahl(v, f"Merkmal {m.name!r}: farbe")
                if m.art not in ARTEN:
                    raise ValueError(f"Merkmal {m.name!r}: art {m.art!r} unbekannt, erlaubt {ARTEN}")
                if m.art == "farbe" and (not m.farbe or len(m.farbe) != 3):
                    raise ValueError(f"Merkmal {m.name!r}: farbe braucht drei Werte (RGB)")
                if m.art == "kante" and (m.dunkel not in ("oben", "unten") or not 0 < m.faktor < 1.5
                                         or m.rechteck[3] < 2):
                    raise ValueError(f"Merkmal {m.name!r}: Kante braucht dunkel oben|unten, "
                                     "faktor zwischen 0 und 1.5 und mindestens 2 px Hoehe")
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
        return cls(id=pid, name=d.get("name") or pid, aufloesung=aufloesung,
                   bereiche=bereiche, stimmen=stimmen)

    def als_dict(self) -> dict:
        d = asdict(self)
        d.pop("id")
        for b in d["bereiche"]:
            for m in b["merkmale"]:
                if not m["ausschluss"]:
                    m.pop("ausschluss")
                weg = ("art", "dunkel", "faktor") if m["art"] == "farbe" else ("farbe", "toleranz")
                for k in weg:
                    m.pop(k)
            if b["sprecher"] is None:
                b.pop("sprecher")
            if b["stabil_bilder"] == 1:
                b.pop("stabil_bilder")
            if b["auswahl"] is None:
                b.pop("auswahl")
            if not b["sprecher_im_text"]:
                b.pop("sprecher_im_text")
            if b["schrift_ab"] is None:
                b.pop("schrift_ab")
        if d["stimmen"] is None:
            d.pop("stimmen")
        return d


_WORT = r"[A-ZÄÖÜ][\w-]*\.?"
NAME_VORN = re.compile(rf"({_WORT}(?: {_WORT}){{0,2}}):\s+(\S.*)", re.S)


def name_vorn(text: str) -> tuple[str, str]:
    """Trennt einen Namen vorn im Text ab: „Lukas: Hey …“ -> („Lukas“, „Hey …“). Als Name gelten
    hoechstens drei grossgeschriebene Woerter vor dem Doppelpunkt („Prof. Eich“), sonst ("", text)."""
    m = NAME_VORN.fullmatch((text or "").strip())
    return (m.group(1), m.group(2).strip()) if m else ("", text)


def _namensform(name: str) -> str:
    return re.sub(r"[^0-9a-zäöüß]", "", (name or "").lower())


namensform = _namensform  # fuer die Web-Oberflaeche: dieselbe Figur trotz Lesefehlern


def stimme_fuer(profil: Profil, name: str | None) -> str | None:
    """Stimme fuer den gelesenen Namen: Figur (auch bei kleinen Lesefehlern), dann Muster, dann
    Standard. None, wenn das Profil keine Stimmen festlegt (dann nimmt der Dienst seine Standardstimme)."""
    return stimme_mit_grund(profil, name)[0]


def stimme_mit_grund(profil: Profil, name: str | None) -> tuple[str | None, str | None]:
    """Wie stimme_fuer, dazu woher die Stimme kommt: "figur", "muster", "standard" oder None."""
    s = profil.stimmen
    if s is None:
        return None, None
    form = _namensform(name)
    if not form:
        return s.standard, "standard"
    formen = {_namensform(k): v for k, v in s.figuren.items()}
    if form in formen:
        return formen[form], "figur"
    nah = difflib.get_close_matches(form, list(formen), n=1, cutoff=0.85)
    if nah:
        return formen[nah[0]], "figur"
    for muster, stimme in s.muster.items():
        if re.search(muster, name, re.IGNORECASE):
            return stimme, "muster"
    return s.standard, "standard"


def _zahl(wert, was: str) -> float:
    """Eine endliche Zahl, sonst ValueError. Mit null oder NaN scheiterte erst die Schleife, in jedem Takt."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)) or not math.isfinite(wert):
        raise ValueError(f"{was}: {wert!r} ist keine Zahl")
    return wert


def _rechteck(r) -> list[int]:
    r = [int(round(_zahl(float(v), "Rechteck"))) for v in r]
    if len(r) != 4 or r[2] <= 0 or r[3] <= 0:
        raise ValueError(f"Rechteck braucht [x, y, breite, hoehe] mit Breite und Hoehe > 0: {r}")
    return r


def mit_zuordnung(profil: Profil, zuordnung: dict | None) -> Profil:
    """Profil mit der Zuordnung aus der Web-Oberflaeche (Issue #33): Sie gewinnt gegen das YAML,
    auch wenn die Figur dort etwas anders geschrieben ist. Muster bleiben, wie sie sind."""
    zuordnung = zuordnung or {}
    eigene = {str(k): str(v) for k, v in (zuordnung.get("figuren") or {}).items()}
    if not eigene and not zuordnung.get("standard"):
        return profil
    # Legt das Profil nichts fest, bleibt es bei der Standardstimme des Dienstes.
    alt = profil.stimmen or Stimmen(standard=None)
    formen = {_namensform(k) for k in eigene}
    figuren = {k: v for k, v in alt.figuren.items() if _namensform(k) not in formen}
    figuren.update(eigene)
    stimmen = Stimmen(standard=zuordnung.get("standard") or alt.standard,
                      figuren=figuren, muster=dict(alt.muster))
    return replace(profil, stimmen=stimmen)


SCHALTERDATEI = "schalter.json"
STIMMDATEI = "stimmen.json"
FIGURENDATEI = "figuren.json"
KLANGDATEI = "einstellungen.json"  # Tempo und Lautstaerke der Stimme, fuer alle Spiele
_JSON_LOCK = threading.Lock()  # Vorleser-Faden und Web-Anfragen schreiben dieselben Dateien


def slug(name: str) -> str:
    s = name.lower().translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}))
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "profil"


def schreibe_ganz(pfad: Path, text: str):
    """Erst daneben schreiben, dann tauschen: Bei voller Platte oder einem Absturz bleibt der alte Stand."""
    tmp = pfad.with_name(f".{pfad.name}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(pfad)
    finally:
        tmp.unlink(missing_ok=True)


class Profilablage:
    """Profile als YAML-Dateien in einem Ordner, eine je Spiel."""

    def __init__(self, ordner: Path):
        self.ordner = Path(ordner)

    def liste(self) -> list[Profil]:
        profile = []
        for p in sorted(self.ordner.glob("*.yaml")):
            try:
                profile.append(self.lade(p.stem))
            except ValueError:
                continue  # kaputtes Profil nicht anbieten; die Web-Oberflaeche zeigt nur gueltige
        return profile

    def lade(self, pid: str) -> Profil:
        """Wirft FileNotFoundError, wenn es fehlt, und ValueError, wenn es kaputt ist, auch bei
        Tippfehlern im YAML: Antwortlisten stehen dort von Hand, und die Aufrufer fangen nur das."""
        pfad = self._pfad(pid)
        try:
            return Profil.aus_dict(pid, yaml.safe_load(pfad.read_text(encoding="utf-8")) or {})
        except (yaml.YAMLError, KeyError, TypeError, AttributeError) as e:
            raise ValueError(f"Profil {pid} ist kaputt: {type(e).__name__}: {e}") from e

    def gibt_es(self, pid: str) -> bool:
        return self._pfad(pid).exists()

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
        schreibe_ganz(pfad, "\n".join(kopf) + "\n" + text)
        return pfad

    # Schalter je Bereich (Issue #25): eigene Datei, damit das Umschalten die Kommentare im
    # Profil nicht anfasst. Fehlt ein Eintrag, ist der Bereich an.
    def abgeschaltet(self, pid: str) -> set[str]:
        self._pfad(pid)
        return set(self._json(SCHALTERDATEI).get(pid) or [])

    def schalte(self, pid: str, bereich: str, an: bool) -> set[str]:
        with _JSON_LOCK:
            aus = self.abgeschaltet(pid)
            aus.discard(bereich) if an else aus.add(bereich)
            daten = self._json(SCHALTERDATEI, aendern=True)
            if aus:
                daten[pid] = sorted(aus)
            else:
                daten.pop(pid, None)
            self._json_schreiben(SCHALTERDATEI, daten)
        return aus

    # --- Stimmen aus der Web-Oberflaeche (Issue #33) ---
    # Wie die Schalter in eigenen Dateien: Die Zuordnung liegt ueber dem YAML und laesst dessen
    # Kommentare in Ruhe, die gehoerten Namen sind Beobachtung, kein Profil. Beide gitignored.

    def _json(self, name: str, aendern: bool = False) -> dict:
        """aendern: Der Aufrufer schreibt die Datei gleich neu. Ist sie kaputt (von Hand bearbeitet),
        kommt sie vorher beiseite, sonst waere alles andere darin still weg."""
        pfad = self.ordner / name
        try:
            daten = json.loads(pfad.read_text(encoding="utf-8-sig"))  # -sig: Windows-Editoren setzen ein BOM
            if isinstance(daten, dict):
                return daten
        except FileNotFoundError:
            return {}
        except ValueError:
            pass
        if aendern:
            rest = pfad.with_name(f"{name}.kaputt-{time.strftime('%Y%m%d-%H%M%S')}")
            pfad.replace(rest)
            log.warning("%s ist nicht lesbar, liegt jetzt als %s daneben", name, rest.name)
        return {}

    def _json_schreiben(self, name: str, daten: dict):
        self.ordner.mkdir(parents=True, exist_ok=True)
        schreibe_ganz(self.ordner / name, json.dumps(daten, ensure_ascii=False, indent=1) + "\n")

    def stimmzuordnung(self, pid: str) -> dict:
        """{"standard": Stimme oder fehlt, "figuren": {Name: Stimme}} aus profile/stimmen.json."""
        self._pfad(pid)
        z = self._json(STIMMDATEI).get(pid) or {}
        return {"standard": z.get("standard"), "figuren": dict(z.get("figuren") or {})}

    def ordne_zu(self, pid: str, figur: str | None = None, stimme: str | None = None,
                 standard: bool = False) -> dict:
        """Eine Figur (oder mit standard=True die Standardstimme) einer Stimme zuordnen.
        stimme=None loescht die eigene Zuordnung, dann gilt wieder das Profil."""
        self._pfad(pid)
        with _JSON_LOCK:
            daten = self._json(STIMMDATEI, aendern=True)
            z = daten.setdefault(pid, {})
            if standard:
                if stimme:
                    z["standard"] = stimme
                else:
                    z.pop("standard", None)
            else:
                name = (figur or "").strip()
                if not _namensform(name):
                    raise ValueError("Figur ohne Namen")
                figuren = z.setdefault("figuren", {})
                for k in [k for k in figuren if _namensform(k) == _namensform(name)]:
                    figuren.pop(k)
                if stimme:
                    figuren[name] = stimme
                if not figuren:
                    z.pop("figuren")
            if not z:
                daten.pop(pid)
            self._json_schreiben(STIMMDATEI, daten)
        return self.stimmzuordnung(pid)

    def stimme_entfernt(self, stimme: str):
        """Eine geloeschte Stimme aus allen Zuordnungen nehmen; dort gilt dann wieder das Profil."""
        with _JSON_LOCK:
            daten = self._json(STIMMDATEI, aendern=True)
            for pid in list(daten):
                z = daten[pid]
                if z.get("standard") == stimme:
                    z.pop("standard")
                z["figuren"] = {k: v for k, v in (z.get("figuren") or {}).items() if v != stimme}
                if not z["figuren"]:
                    z.pop("figuren")
                if not z:
                    daten.pop(pid)
            self._json_schreiben(STIMMDATEI, daten)

    def einstellungen(self) -> dict:
        """{"tempo", "lautstaerke"}; was fehlt oder unbrauchbar ist, ist 1.0."""
        roh = self._json(KLANGDATEI)
        werte = {}
        for name, (von, bis) in (("tempo", TEMPO), ("lautstaerke", LAUTSTAERKE)):
            w = roh.get(name)
            gut = isinstance(w, (int, float)) and not isinstance(w, bool) and von <= w <= bis
            werte[name] = float(w) if gut else 1.0
        return werte

    def merke_einstellungen(self, werte: dict):
        with _JSON_LOCK:
            self._json_schreiben(KLANGDATEI, {**self._json(KLANGDATEI, aendern=True), **werte})

    def lade_zum_lesen(self, pid: str) -> Profil:
        """Das Profil, wie der Vorleser es braucht: YAML plus Zuordnung aus der Web-Oberflaeche."""
        return mit_zuordnung(self.lade(pid), self.stimmzuordnung(pid))

    def merke_figur(self, pid: str, name: str):
        """Einen gelesenen Namen zaehlen. Kleine Lesefehler zaehlen zur selben Figur (wie stimme_fuer)."""
        form = _namensform(name)
        if not form:
            return
        with _JSON_LOCK:
            daten = self._json(FIGURENDATEI, aendern=True)
            figuren = daten.setdefault(pid, {})
            schluessel = form if form in figuren else next(
                iter(difflib.get_close_matches(form, list(figuren), n=1, cutoff=0.85)), form)
            e = figuren.setdefault(schluessel, {"name": name.strip(), "anzahl": 0})
            if schluessel == form:
                e["name"] = name.strip()
            e["anzahl"] += 1
            e["zuletzt"] = time.strftime("%Y-%m-%d %H:%M")
            self._json_schreiben(FIGURENDATEI, daten)

    def gehoerte_figuren(self, pid: str) -> list[dict]:
        """[{"name", "anzahl", "zuletzt"}], die haeufigsten zuerst."""
        self._pfad(pid)
        figuren = (self._json(FIGURENDATEI).get(pid) or {}).values()
        return sorted(figuren, key=lambda e: (-e["anzahl"], e["name"].lower()))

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


def kantenanteil(bild: np.ndarray, rechteck: list[int], profil: Profil, dunkel: str = "unten",
                 faktor: float = 0.8) -> float:
    """Anteil der Spalten im Rechteck, in denen die dunkle Haelfte hoechstens faktor mal so hell
    ist wie die helle. Rechteck quer ueber die Kante der Box legen, Haelften oben und unten."""
    teil = ausschnitt(bild, rechteck, profil)
    if teil.shape[0] < 2 or teil.shape[1] == 0:
        return 0.0
    grau = teil.astype(np.float32).mean(axis=2)
    mitte = grau.shape[0] // 2
    oben, unten = grau[:mitte].mean(axis=0), grau[mitte:].mean(axis=0)
    innen, aussen = (unten, oben) if dunkel == "unten" else (oben, unten)
    return float(((aussen >= KANTE_MIN_HELL) & (innen <= faktor * aussen)).mean())


def merkmal_anteil(bild: np.ndarray, m: Merkmal, profil: Profil) -> float:
    if m.art == "kante":
        return kantenanteil(bild, m.rechteck, profil, m.dunkel, m.faktor)
    return farbanteil(bild, m.rechteck, profil, m.farbe, m.toleranz)


def merkmale_pruefen(bild: np.ndarray, bereich: Bereich, profil: Profil) -> list[dict]:
    ergebnis = []
    for m in bereich.merkmale:
        anteil = merkmal_anteil(bild, m, profil)
        da = anteil >= m.mindestanteil
        ergebnis.append({"name": m.name, "anteil": round(anteil, 3), "ausschluss": m.ausschluss,
                         "ok": not da if m.ausschluss else da})
    return ergebnis


def box_da(bild: np.ndarray, bereich: Bereich, profil: Profil) -> bool:
    if not all(m["ok"] for m in merkmale_pruefen(bild, bereich, profil)):
        return False
    return bereich.auswahl is None or auswahl_finden(bild, bereich, profil) is not None


def _linien(werte: np.ndarray, schwelle: float) -> list[tuple[int, float]]:
    """Zusammenhaengende Zeilen ueber der Schwelle als (Mitte, hellster Wert)."""
    linien, start = [], None
    for i, v in enumerate(list(werte) + [-1.0]):
        if v >= schwelle and start is None:
            start = i
        elif v < schwelle and start is not None:
            linien.append(((start + i - 1) // 2, float(werte[start:i].max())))
            start = None
    return linien


def auswahl_finden(bild: np.ndarray, bereich: Bereich, profil: Profil) -> list[int] | None:
    """Textrechteck (Profilkoordinaten) des gewaehlten Eintrags, oder None, wenn keiner hell
    umrahmt ist. Zwei helle Zeilen im Abstand hoehe +- spiel, innen daneben dunkel."""
    a = bereich.auswahl
    if a is None:
        return None
    x, y, w, h = skaliert(a.spalte, profil, bild)
    teil = bild[y:y + h, x:x + w]
    if teil.size == 0:
        return None
    zeilen = np.median(teil.astype(np.float32).mean(axis=2), axis=1)
    fy = bild.shape[0] / profil.aufloesung[1]
    hoehe, spiel, rand = a.hoehe * fy, max(1.0, a.spiel * fy), max(2, round(4 * fy))
    linien = _linien(zeilen, a.hell)
    beste = None
    for i, (oben, hell_o) in enumerate(linien):
        for unten, hell_u in linien[i + 1:]:
            if abs(unten - oben - hoehe) > spiel:
                continue
            innen = np.concatenate([zeilen[oben + rand:oben + 2 * rand], zeilen[unten - 2 * rand:unten - rand]])
            if innen.size and innen.max() <= a.innen and (beste is None or hell_o + hell_u > beste[2]):
                beste = (oben, unten, hell_o + hell_u)
    if beste is None:
        return None
    oben, unten = (round((y + v) / fy) for v in beste[:2])
    tx, _, tw, _ = bereich.text
    return [tx, oben + 3, tw, max(1, unten - oben - 6)]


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
    return {"art": "farbe", "farbe": farbe, "toleranz": toleranz,
            "mindestanteil": round(max(0.3, 0.6 * anteil), 2), "anteil_jetzt": round(anteil, 3)}


def kante_vorschlag(bild: np.ndarray, rechteck: list[int], profil: Profil) -> dict:
    """Fuer ein quer ueber eine Boxkante gezogenes Rechteck: welche Haelfte dunkler ist, und ein
    faktor in der Mitte zwischen dem gemessenen Verhaeltnis und 1 (Zelda: 0,6 -> 0,8)."""
    teil = ausschnitt(bild, rechteck, profil)
    if teil.shape[0] < 2 or teil.shape[1] == 0:
        raise ValueError("Rechteck zu klein: quer ueber die Kante ziehen, oben und unten etwas Rand")
    grau = teil.astype(np.float32).mean(axis=2)
    mitte = grau.shape[0] // 2
    oben, unten = float(np.median(grau[:mitte])), float(np.median(grau[mitte:]))
    dunkel = "unten" if unten <= oben else "oben"
    verhaeltnis = min(oben, unten) / max(oben, unten, 1.0)
    faktor = round(min(0.9, (verhaeltnis + 1) / 2), 2)
    anteil = kantenanteil(bild, rechteck, profil, dunkel, faktor)
    return {"art": "kante", "dunkel": dunkel, "faktor": faktor, "verhaeltnis": round(verhaeltnis, 2),
            "mindestanteil": round(max(0.3, 0.6 * anteil), 2), "anteil_jetzt": round(anteil, 3)}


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


def fingerabdruck(bild: np.ndarray, rechteck: list[int], profil: Profil,
                  schrift_ab: float | None = None) -> np.ndarray:
    """Verkleinertes Graubild des Textbereichs. Mit schrift_ab zaehlt nur die helle Schrift."""
    teil = ausschnitt(bild, rechteck, profil)
    if schrift_ab is None:
        grau = Image.fromarray(teil).convert("L")
    else:
        grau = Image.fromarray(((teil.max(axis=2) >= schrift_ab) * 255).astype(np.uint8))
    grau = grau.resize(FINGERABDRUCK_GROESSE, Image.BOX)
    return np.asarray(grau, dtype=np.float32)


def abweichung(a: np.ndarray | None, b: np.ndarray | None) -> float:
    if a is None or b is None:
        return float("inf")
    return float(np.abs(a - b).mean())


def gleich_aussehend(a: np.ndarray | None, b: np.ndarray | None) -> bool:
    """Zeigt der Textbereich dasselbe? Kleine mittlere Abweichung und kaum eine Zelle, die sich
    stark aendert; ein paar neue Buchstaben genuegen fuer "anders"."""
    if a is None or b is None:
        return False
    d = np.abs(a - b)
    return float(d.mean()) <= FINGERABDRUCK_SCHWELLE and int((d > FINGERABDRUCK_ZELLE_STARK).sum()) < FINGERABDRUCK_ZELLEN
