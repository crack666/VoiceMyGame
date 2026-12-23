"""Protokoll der Ansagen (Issue #42): zu jeder Ansage der Text, der Screenshot und der erzeugte Ton.

Zum Nachsehen („was stand da, was kam aus dem Lautsprecher?“) und zum Nachspielen mit anderen
Stimmen oder Engines. Der Ton gehoert dazu, weil Pocket bei jeder Ansage anders wuerfelt: Aus dem
Text allein laesst sich ein Versprecher nicht wiederholen.

    protokoll/2026-12-20/ansagen.jsonl          eine Zeile je Ansage, Nachtraege mit derselben id
    protokoll/2026-12-20/20261220-125257.jpg    der Screenshot, unveraendert vom TV
    protokoll/2026-12-20/20261220-125257.wav    der Ton, so wie er zum TV ging

Nur lokal (gitignored). Alte Tage verschwinden von selbst, nach Alter und nach Gesamtgroesse.
Geschrieben wird in einem eigenen Faden: Eine volle oder langsame Platte haelt das Vorlesen nie auf.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import logging
import queue
import re
import shutil
import threading
from collections.abc import Callable
from pathlib import Path

from .stimmablage import als_wav

log = logging.getLogger(__name__)

TAG = re.compile(r"\d{4}-\d{2}-\d{2}")
ID = re.compile(r"\d{8}-\d{6}(-\d+)?")
MB = 1024 * 1024


def tag_aus(kennung: str) -> str:
    if not ID.fullmatch(kennung or ""):
        raise ValueError(f"ungueltige Kennung {kennung!r}")
    return f"{kennung[:4]}-{kennung[4:6]}-{kennung[6:8]}"


def lies_tag(ordner: Path, tag: str) -> list[dict]:
    """Alle Ansagen eines Tages in zeitlicher Folge, Nachtraege eingerechnet. Eine halbe letzte
    Zeile (Absturz beim Schreiben) wird uebergangen."""
    if not TAG.fullmatch(tag or ""):
        raise ValueError(f"ungueltiger Tag {tag!r}")
    pfad = Path(ordner) / tag / "ansagen.jsonl"
    if not pfad.is_file():
        return []
    eintraege: dict[str, dict] = {}
    # Bytes, damit eine mitten im Umlaut abgerissene Zeile nur sich selbst kostet, nicht den ganzen Tag
    for zeile in pfad.read_bytes().split(b"\n"):
        try:
            e = json.loads(zeile)
            eintraege.setdefault(e["id"], {}).update(e)
        except (ValueError, KeyError, TypeError):
            continue
    return [e for e in eintraege.values() if "text" in e]


def tagesordner(ordner: Path) -> list[Path]:
    """Nur Ordner mit Datum als Name, der aelteste zuerst. Anderes fasst das Aufraeumen nie an."""
    if not Path(ordner).is_dir():
        return []
    return sorted(p for p in Path(ordner).iterdir()
                  if TAG.fullmatch(p.name) and p.is_dir() and not p.is_symlink())


class Mitschnitt:
    """Nachtraege zu einer Ansage, waehrend sie laeuft. Der Sprecher ruft ton() einmal am Ende der
    Erzeugung und abgebrochen(), wenn sie am TV vorzeitig verstummt."""

    def __init__(self, protokoll: "Protokoll", kennung: str):
        self._protokoll, self.kennung = protokoll, kennung

    def ton(self, pcm: bytes, rate: int, gesprochen: str | None = None, ganz: bool = True):
        """gesprochen: nur, wenn die Stimme den Text umgeschrieben hat (Zahlen als Woerter).
        ganz: False, wenn die Ansage abbrach, bevor der ganze Text erzeugt war."""
        zusatz = {**({"gesprochen": gesprochen} if gesprochen else {}), **({} if ganz else {"ton_unvollstaendig": True})}
        if pcm:
            self._protokoll._reihe(self._protokoll._schreibe_ton, self.kennung, pcm, rate, zusatz)

    def abgebrochen(self, nach_s: float):
        self._protokoll._reihe(self._protokoll._schreibe_zeile,
                               {"id": self.kennung, "abgebrochen_nach_s": round(nach_s, 1)})


class Protokoll:
    def __init__(self, ordner: Path, tage: int = 7, max_mb: int = 2000,
                 jetzt: Callable[[], dt.datetime] = dt.datetime.now):
        """tage: so viele Tage vor heute bleiben stehen. max_mb: darueber gehen die aeltesten Tage
        zuerst, der heutige nie."""
        self.ordner = Path(ordner)
        self.tage, self.max_mb = tage, max_mb
        self._jetzt = jetzt
        self._lock = threading.Lock()
        self._stempel, self._nr = "", 0
        self._bytes = 0
        self._aufgeraeumt: str | None = None  # Tag des letzten Aufraeumens
        self._auftraege: queue.Queue = queue.Queue()
        threading.Thread(target=self._schreiber, daemon=True, name="protokoll").start()
        self._reihe(self.aufraeumen)

    # --- Schreiben ---

    def beginne(self, jpeg: bytes | None, **daten) -> Mitschnitt:
        """Eine Ansage eintragen. daten: profil, bereich, text, sprecher, stimme, ..."""
        jetzt = self._jetzt()
        stempel = jetzt.strftime("%Y%m%d-%H%M%S")
        with self._lock:
            self._nr = self._nr + 1 if stempel == self._stempel else 1
            self._stempel = stempel
            kennung = stempel if self._nr == 1 else f"{stempel}-{self._nr}"
        zeile = {"id": kennung, "zeit": jetzt.astimezone().isoformat(timespec="seconds"),
                 **{k: v for k, v in daten.items() if v is not None}}
        self._reihe(self._schreibe_ansage, zeile, jpeg)
        return Mitschnitt(self, kennung)

    def warte(self):
        """Bis alles Eingereihte geschrieben ist (Tests, Ende des Dienstes)."""
        self._auftraege.join()

    def _reihe(self, arbeit: Callable, *args):
        self._auftraege.put((arbeit, args))

    def _schreiber(self):
        while True:
            arbeit, args = self._auftraege.get()
            try:
                arbeit(*args)
            except Exception:  # noqa: BLE001 - das Protokoll darf nie das Vorlesen stoeren
                log.exception("Protokoll: %s fehlgeschlagen", getattr(arbeit, "__name__", arbeit))
            finally:
                self._auftraege.task_done()

    def _pfad(self, kennung: str, endung: str) -> Path:
        return self.ordner / tag_aus(kennung) / f"{kennung}{endung}"

    def _schreibe_ansage(self, zeile: dict, jpeg: bytes | None):
        if self._aufgeraeumt != tag_aus(zeile["id"]):
            self.aufraeumen()
        if jpeg:
            pfad = self._pfad(zeile["id"], ".jpg")
            pfad.parent.mkdir(parents=True, exist_ok=True)
            pfad.write_bytes(jpeg)
            self._bytes += len(jpeg)
        self._schreibe_zeile(zeile)
        if self._bytes > self.max_mb * MB:
            self.aufraeumen()

    def _schreibe_ton(self, kennung: str, pcm: bytes, rate: int, zusatz: dict):
        wav = als_wav(pcm, rate)
        self._pfad(kennung, ".wav").write_bytes(wav)
        self._bytes += len(wav)
        self._schreibe_zeile({"id": kennung, "ton_s": round(len(pcm) / 2 / rate, 2), **zusatz})

    def _schreibe_zeile(self, zeile: dict):
        pfad = self.ordner / tag_aus(zeile["id"]) / "ansagen.jsonl"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        with pfad.open("ab+") as f:
            if f.tell() and f.seek(-1, io.SEEK_END) >= 0 and f.read(1) != b"\n":
                f.write(b"\n")  # nach einem Absturz: nicht an die halbe Zeile anhaengen
            f.write((json.dumps(zeile, ensure_ascii=False) + "\n").encode("utf-8"))

    # --- Aufraeumen ---

    def aufraeumen(self) -> list[str]:
        """Loescht zu alte Tage, danach die aeltesten, bis die Groesse passt. Liefert die geloeschten."""
        heute = self._jetzt().date()
        self._aufgeraeumt = heute.isoformat()
        grenze = (heute - dt.timedelta(days=self.tage)).isoformat()

        def bytes_in(p: Path) -> int:
            return sum(f.stat().st_size for f in p.iterdir() if f.is_file())

        groesse = {p: bytes_in(p) for p in tagesordner(self.ordner)}
        weg = []
        for p in list(groesse):
            zu_gross = sum(groesse.values()) > self.max_mb * MB and p.name < heute.isoformat()
            if p.name < grenze or zu_gross:
                shutil.rmtree(p, ignore_errors=True)
                if p.exists():  # etwa eine Datei, die gerade jemand abspielt; naechstes Mal wieder
                    log.warning("Protokoll: %s laesst sich nicht ganz loeschen", p.name)
                    groesse[p] = bytes_in(p)
                    continue
                weg.append(p.name)
                del groesse[p]
        self._bytes = sum(groesse.values())
        if weg:
            log.info("Protokoll aufgeraeumt: %s", ", ".join(weg))
        if self._bytes > self.max_mb * MB:
            log.warning("Protokoll: der heutige Tag allein hat %d MB (Grenze %d)", self._bytes // MB, self.max_mb)
        return weg

    # --- Lesen ---

    def tagesliste(self) -> list[str]:
        """Tage mit Ansagen, der neueste zuerst."""
        return [p.name for p in reversed(tagesordner(self.ordner)) if (p / "ansagen.jsonl").is_file()]

    def liste(self, tag: str | None = None, profil: str | None = None, suche: str | None = None) -> list[dict]:
        """Ansagen, die neueste zuerst. Ohne tag alle Tage. suche: Teil von Text oder Figur."""
        such = (suche or "").strip().lower()
        treffer = []
        for t in [tag] if tag else self.tagesliste():
            for e in reversed(lies_tag(self.ordner, t)):
                if profil and e.get("profil") != profil:
                    continue
                if such and such not in f"{e['text']} {e.get('sprecher') or ''}".lower():
                    continue
                treffer.append(e)
        return treffer

    def eintrag(self, kennung: str) -> dict:
        for e in lies_tag(self.ordner, tag_aus(kennung)):
            if e["id"] == kennung:
                return e
        raise FileNotFoundError(f"Ansage {kennung} gibt es nicht (mehr)")

    def datei(self, kennung: str, endung: str) -> Path:
        """endung: .jpg (Screenshot) oder .wav (gehoerter Ton)."""
        pfad = self._pfad(kennung, endung)
        if not pfad.is_file():
            raise FileNotFoundError(f"{kennung}{endung} gibt es nicht (mehr)")
        return pfad

    def vorschau(self, kennung: str, breite: int = 320) -> bytes:
        from PIL import Image  # hier, weil die Skripte in experimente/ den Rest ohne PIL nutzen
        with Image.open(self.datei(kennung, ".jpg")) as b:
            b.draft("RGB", (breite * 2, breite * 2))  # JPEG gleich klein dekodieren, spart Zeit
            b = b.convert("RGB")
            b.thumbnail((breite, breite))
            puffer = io.BytesIO()
            b.save(puffer, "JPEG", quality=80)
        return puffer.getvalue()

    def stand(self) -> dict:
        return {"tage_max": self.tage, "mb_max": self.max_mb, "mb": round(self._bytes / MB, 1)}
