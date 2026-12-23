"""Vorleseschleife: Takt, Merkmal, Aenderung, Texterkennung, Ansage, Abbruch (docs/04-architektur.md)."""
from __future__ import annotations

import io
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .ocr import vergleichstext
from .profil import (Profil, auswahl_finden, ausschnitt, box_da, fingerabdruck, gleich_aussehend,
                     name_vorn, stimme_fuer)
from .protokoll import Mitschnitt, Protokoll
from .tv import TvFehler

log = logging.getLogger(__name__)


def jpeg_zu_rgb(daten: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(daten)).convert("RGB"))


class Sprecher:
    """Eine Ansage zur Zeit. Eine neue bricht die laufende ab, auch waehrend der TV noch ausspielt."""

    def __init__(self, tv, stimme_holen: Callable[[], object | None]):
        self.tv = tv
        self._stimme = stimme_holen
        self._lock = threading.Lock()
        self._erzeugung = threading.Lock()  # das Modell rechnet immer nur eine Ansage
        self._nr = 0
        self.aktiv: dict | None = None
        self.letzter_fehler: str | None = None
        self.faden: threading.Thread | None = None  # letzte Ansage, fuer Tests zum Abwarten
        self._ungehoert: set[str] = set()  # Bereiche, deren Ansage am TV-Kanal scheiterte

    def bereit(self) -> bool:
        return self._stimme() is not None

    def ungehoert(self) -> set[str]:
        """Bereiche, deren letzte Ansage den Fernseher nicht (ganz) erreicht hat. Leert die Liste."""
        with self._lock:
            u, self._ungehoert = self._ungehoert, set()
            return u

    def sprich(self, text: str, bereich: str | None = None, warten: bool = False,
               stimme: str | None = None, mitschnitt: Mitschnitt | None = None) -> threading.Thread:
        """mitschnitt: bekommt den erzeugten Ton und einen Abbruch fuer das Protokoll (#42)."""
        with self._lock:
            self._abbrechen()
            self._nr += 1
            self.aktiv = {"nr": self._nr, "text": text, "bereich": bereich, "erzeugt": False,
                          "mitschnitt": mitschnitt, "beginn": None}
            faden = threading.Thread(target=self._lauf, args=(self._nr, text, stimme, mitschnitt), daemon=True)
            self.faden = faden
        faden.start()
        if warten:
            faden.join()
        return faden

    def erzeuge(self, text: str, stimme: str | None = None, warten_s: float = 15.0) -> tuple[bytes, int]:
        """Ganze Ansage als PCM s16le mono, ohne den TV (Probe im Browser, #33). Wartet, bis das
        Modell frei ist; eine laufende Ansage am TV geht vor."""
        quelle = self._stimme()
        if quelle is None:
            raise RuntimeError("Stimme noch nicht geladen")
        if not self._erzeugung.acquire(timeout=warten_s):
            raise TimeoutError("Die Stimme ist gerade belegt")
        try:
            stuecke = quelle.sprich(text, stimme) if stimme else quelle.sprich(text)
            return b"".join(stuecke), quelle.rate
        finally:
            self._erzeugung.release()

    def beschaeftigt(self, ausser: str | None = None) -> bool:
        """Ist eine Ansage eines anderen Bereichs noch hoerbar (wird erzeugt oder spielt am TV)?"""
        with self._lock:
            a = self.aktiv
            if a is None or (ausser is not None and a["bereich"] == ausser):
                return False
            return not a["erzeugt"] or bool(self.tv.ansage_laeuft)

    def abbrechen(self, bereich: str | None = None) -> bool:
        """True, wenn dabei wirklich etwas verstummt ist."""
        with self._lock:
            a = self.aktiv
            if a is None or (bereich is not None and a["bereich"] != bereich):
                return False
            return self._abbrechen()

    def _abbrechen(self) -> bool:
        a, self.aktiv = self.aktiv, None
        if a is None:
            return False
        if not (self.tv.ansage_laeuft or not a["erzeugt"]):
            return False
        try:
            self.tv.ansage_abbruch()
        except TvFehler as e:
            log.warning("Abbruch nicht zugestellt: %s", e)
        if a["mitschnitt"] is not None:
            a["mitschnitt"].abgebrochen(time.monotonic() - a["beginn"] if a["beginn"] else 0.0)
        return True

    def _gilt(self, nr: int) -> bool:
        return self.aktiv is not None and self.aktiv["nr"] == nr

    def _lauf(self, nr: int, text: str, stimme_name: str | None = None,
              mitschnitt: Mitschnitt | None = None):
        with self._erzeugung:
            if not self._gilt(nr):
                return
            stimme = self._stimme()
            if stimme is None:
                self.letzter_fehler = "Stimme noch nicht geladen"
                with self._lock:
                    if self._gilt(nr):
                        self.aktiv = None
                return
            gestartet = False
            ton: list[bytes] = []
            ganz = False
            stuecke = None
            try:
                stuecke = stimme.sprich(text, stimme_name) if stimme_name else stimme.sprich(text)
                for pcm in stuecke:
                    ton.append(pcm)
                    with self._lock:
                        if not self._gilt(nr):
                            return
                        if not gestartet:
                            self.tv.ansage_start(stimme.rate)
                            gestartet = True
                            self.aktiv["beginn"] = time.monotonic()
                        self.tv.ansage_daten(pcm)
                ganz = True
                with self._lock:
                    if self._gilt(nr):
                        if gestartet:
                            self.tv.ansage_ende()
                        self.aktiv["erzeugt"] = True
                self.letzter_fehler = None
            except TvFehler as e:
                self.letzter_fehler = str(e)
                log.warning("Ansage fehlgeschlagen: %s", e)
                with self._lock:
                    if self._gilt(nr):
                        if self.aktiv["bereich"] is not None:
                            self._ungehoert.add(self.aktiv["bereich"])
                        self.aktiv = None
            except Exception as e:  # noqa: BLE001 - ein Fehler der Engine darf nichts blockieren
                # Bliebe die Ansage als "wird erzeugt" stehen, wartete eine Antwortliste ewig (#25).
                self.letzter_fehler = f"{type(e).__name__}: {e}"
                log.exception("Stimme gescheitert")
                with self._lock:
                    if self._gilt(nr):
                        self._abbrechen()
            finally:
                # Hier, solange _erzeugung gehalten wird: Die Stimme hoert auf zu rechnen, bevor die
                # naechste Ansage dasselbe Modell benutzt.
                if hasattr(stuecke, "close"):
                    stuecke.close()
                if mitschnitt is not None:
                    umschrift = getattr(stimme, "sprechtext", None)
                    gesprochen = umschrift(text) if umschrift else text
                    mitschnitt.ton(b"".join(ton), stimme.rate, gesprochen if gesprochen != text else None, ganz)


@dataclass
class BereichZustand:
    da: bool = False
    gelesen_fp: np.ndarray | None = None
    gelesen_text: str | None = None
    kandidat_fp: np.ndarray | None = None
    kandidat_n: int = 0
    wiederholt: str | None = None  # Text, der nach einem Abriss des TV-Kanals noch einmal drankam


class Vorleser:
    """Liest mit, solange ein Profil aktiv ist. Nach dem Start ist nichts aktiv (Muss 7)."""

    def __init__(self, tv, ocr_holen: Callable[[], object | None], sprecher: Sprecher,
                 takt: float = 1.0, eingang_praefix: str = "com.webos.app.hdmi",
                 eingang_alle_s: float = 10.0, uhr: Callable[[], float] = time.monotonic):
        self.tv = tv
        self._ocr = ocr_holen
        self.sprecher = sprecher
        self.takt = takt
        self.eingang_praefix = eingang_praefix
        self.eingang_alle_s = eingang_alle_s
        self.uhr = uhr
        self.profil: Profil | None = None
        self.status = "aus"
        self.verlauf: deque[dict] = deque(maxlen=50)
        self.letzte_takt_ms: int | None = None
        self._zustaende: dict[str, BereichZustand] = {}
        self.abgeschaltet: set[str] = set()  # Bereiche, die gerade nicht vorgelesen werden (#25)
        self._eingang: tuple[float, bool, str] | None = None  # (geprueft um, ok, app)
        self._halt = threading.Event()
        self._faden: threading.Thread | None = None
        self._lock = threading.Lock()
        # an() und aus() nur nacheinander: Zwei gleichzeitige an() starteten zwei Schleifen, und nur
        # die zweite liess sich noch beenden.
        self._schalten = threading.RLock()
        # Bekommt (Profil-ID, Name) jeder gelesenen Figur, um wiederkehrende zu zaehlen (#33).
        self.figur_gehoert: Callable[[str, str], None] | None = None
        self.protokoll: Protokoll | None = None  # Text, Bild und Ton jeder Ansage (#42)

    # --- Schalten ---

    def an(self, profil: Profil, abgeschaltet=()):
        with self._schalten:
            self._an(profil, abgeschaltet)

    def _an(self, profil: Profil, abgeschaltet):
        self.aus(notieren=False)
        with self._lock:
            self.profil = profil
            self.abgeschaltet = set(abgeschaltet)
            self._zustaende = {b.name: BereichZustand() for b in profil.bereiche}
            self._eingang = None
            self._halt = threading.Event()
            self.status = "startet"
            self._faden = threading.Thread(target=self._lauf, args=(self._halt,), daemon=True,
                                           name="vorleser")
        self.notiere("an", profil=profil.name)
        self._faden.start()

    def profil_tauschen(self, profil: Profil) -> bool:
        """Das laufende Profil ersetzen, ohne neu anzufangen, etwa nach einer neuen Stimmzuordnung.
        Nur, wenn genau dieses Profil laeuft."""
        with self._lock:
            if self.profil is None or self.profil.id != profil.id:
                return False
            self.profil = profil
            return True

    def bereich_schalten(self, name: str, an: bool):
        """Einen Bereich des aktiven Profils ab- oder wieder einschalten, sofort wirksam."""
        if an:
            self.abgeschaltet.discard(name)
            return
        self.abgeschaltet.add(name)
        self.sprecher.abbrechen(bereich=name)
        self._zustaende[name] = BereichZustand()

    def aus(self, notieren: bool = True):
        with self._schalten:
            self._aus(notieren)

    def _aus(self, notieren: bool):
        with self._lock:
            war = self.profil
            self._halt.set()
            faden, self._faden = self._faden, None
            self.profil = None
            self.status = "aus"
        if faden is not None and faden is not threading.current_thread():
            faden.join(timeout=5)
        self.sprecher.abbrechen()
        if war is not None and notieren:
            self.notiere("aus", profil=war.name)

    def notiere(self, art: str, **kw):
        self.verlauf.appendleft({"zeit": time.strftime("%H:%M:%S"), "art": art, **kw})

    # --- Ein Bild verarbeiten ---

    def schritt(self, rgb: np.ndarray, jpeg: bytes | None = None):
        """jpeg: dasselbe Bild, wie es vom TV kam, fuer das Protokoll."""
        profil = self.profil
        if profil is None:
            return
        # Riss der TV-Kanal mitten in der Ansage, noch einmal lesen, solange die Box steht. Je Text nur
        # einmal, sonst finge ein Kanal, der an jeder Ansage scheitert, immer wieder von vorn an.
        for name in self.sprecher.ungehoert():
            z = self._zustaende.get(name)
            if z is not None and z.gelesen_text != z.wiederholt:
                self._zustaende[name] = BereichZustand(wiederholt=z.gelesen_text)
        # Antwortlisten zuletzt: Sie warten, bis die Frage gelesen ist (#25).
        offen = False  # eine andere Box ist neu, aber noch nicht gelesen (wartet auf stabil_bilder)
        for b in sorted(profil.bereiche, key=lambda x: x.auswahl is not None):
            if b.name in self.abgeschaltet:
                continue
            z = self._zustaende.setdefault(b.name, BereichZustand())
            if not box_da(rgb, b, profil):
                if z.da and self.sprecher.abbrechen(bereich=b.name):
                    self.notiere("abgebrochen", bereich=b.name, grund="Box weg")
                # Dieselbe Box spaeter wieder (erneut angesprochen) wird wieder gelesen.
                self._zustaende[b.name] = BereichZustand()
                continue
            z.da = True
            # Bei einer Antwortliste wird nur der gewaehlte Eintrag gelesen (#25).
            textrechteck = auswahl_finden(rgb, b, profil) if b.auswahl else b.text
            fp = fingerabdruck(rgb, textrechteck, profil, b.schrift_ab)
            if gleich_aussehend(fp, z.gelesen_fp):
                z.kandidat_fp, z.kandidat_n = None, 0
                continue
            if gleich_aussehend(fp, z.kandidat_fp):
                z.kandidat_n += 1
            else:
                z.kandidat_fp, z.kandidat_n = fp, 1
            if z.kandidat_n < b.stabil_bilder:
                offen = offen or not b.auswahl
                continue
            if b.auswahl and (offen or self.sprecher.beschaeftigt(ausser=b.name)):
                continue  # die Frage erst ausreden lassen; im naechsten Takt wieder (#25)
            ocr = self._ocr()
            if ocr is None or not self.sprecher.bereit():  # im naechsten Takt noch einmal versuchen
                self.status = "wartet auf die " + ("Texterkennung" if ocr is None else "Stimme")
                continue
            t0 = time.perf_counter()
            # Als gelesen gilt die Box erst nach der Erkennung: Wirft die, kommt sie wieder dran.
            text = ocr.lies(ausschnitt(rgb, textrechteck, profil))
            # Name vorn im Text (#35) vor dem Vergleich abtrennen, sonst gaelte dieselbe Box mit
            # und ohne Namen als neu
            name, text = name_vorn(text) if b.sprecher_im_text else ("", text)
            leer = not vergleichstext(text)
            bekannt = not leer and vergleichstext(text) == vergleichstext(z.gelesen_text)
            if b.sprecher and not b.sprecher_im_text and not leer and not bekannt:
                name = ocr.lies(ausschnitt(rgb, b.sprecher, profil)).strip()
            z.gelesen_fp, z.kandidat_fp, z.kandidat_n = fp, None, 0
            if leer:
                self.notiere("leer", bereich=b.name, ocr_ms=round((time.perf_counter() - t0) * 1000))
                continue
            if bekannt:
                continue  # gleiche Box, nur die Pixel haben sich bewegt (Muss 6)
            # Waehrend der Erkennung ausgeschaltet oder das Spiel gewechselt: nicht mehr sprechen
            jetzt = self.profil
            if jetzt is None or jetzt.id != profil.id:
                return
            if b.name in self.abgeschaltet:
                continue
            if name and self.figur_gehoert is not None:
                try:
                    self.figur_gehoert(profil.id, name)
                except Exception:  # noqa: BLE001 - Zaehlen darf das Vorlesen nie aufhalten
                    log.exception("Figur nicht gemerkt")
            stimme = stimme_fuer(profil, name)
            ms = round((time.perf_counter() - t0) * 1000)
            z.gelesen_text = text
            mitschnitt = None
            if self.protokoll is not None:
                mitschnitt = self.protokoll.beginne(
                    jpeg, profil=profil.id, bereich=b.name, text=text, sprecher=name or None,
                    stimme=stimme, ocr_ms=ms, rechteck=[int(v) for v in textrechteck])
            self.sprecher.sprich(text, bereich=b.name, stimme=stimme, mitschnitt=mitschnitt)
            self.notiere("vorgelesen", bereich=b.name, text=text, ocr_ms=ms, sprecher=name or None,
                         stimme=stimme)

    # --- Takt ---

    def eingang_ok(self) -> tuple[bool, str]:
        if not self.eingang_praefix:
            return True, ""
        jetzt = self.uhr()
        if self._eingang is None or jetzt - self._eingang[0] >= self.eingang_alle_s:
            app = self.tv.vordergrund()
            self._eingang = (jetzt, app.startswith(self.eingang_praefix), app)
        return self._eingang[1], self._eingang[2]

    def _lauf(self, halt: threading.Event):
        pausiert = False
        while not halt.is_set():
            t0 = self.uhr()
            try:
                ok, app = self.eingang_ok()
                if not ok:
                    if not pausiert:
                        self.notiere("pausiert", grund=f"Vorne ist {app or 'nichts'}, kein HDMI-Eingang")
                        # Mitten in der Ansage weggeschaltet: Steht die Box danach noch da, wird sie
                        # von vorn gelesen. Was zu Ende gehoert wurde, bleibt gelesen.
                        bereich = (self.sprecher.aktiv or {}).get("bereich")
                        if self.sprecher.abbrechen() and bereich is not None:
                            self._zustaende[bereich] = BereichZustand()
                        pausiert = True
                    self.status = f"pausiert: vorne ist {app or 'nichts'}"
                else:
                    pausiert = False
                    jpeg = self.tv.screenshot()
                    rgb = jpeg_zu_rgb(jpeg)
                    if halt.is_set():
                        break
                    self.status = "liest mit"
                    self.schritt(rgb, jpeg)
                    self.letzte_takt_ms = round((self.uhr() - t0) * 1000)
            except TvFehler as e:
                # Ist der Kanal weg, nennt die Fernseher-Kachel den Grund schon (#29).
                self.status = "wartet auf den Fernseher" if not self.tv.verbunden else f"Fernseher: {e}"
            except Exception as e:  # noqa: BLE001 - die Schleife darf nicht sterben
                log.exception("Fehler im Takt")
                self.status = f"Fehler: {e}"
            halt.wait(max(0.0, self.takt - (self.uhr() - t0)))
