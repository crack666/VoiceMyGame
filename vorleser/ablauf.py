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

from .klang import GeraetAusgabe, aufbereiten, pause_davor
from .ocr import derselbe_text, vergleichstext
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
        self.geraet = GeraetAusgabe()
        self.ausgabe = tv  # tv oder geraet, umgestellt mit waehle_ausgabe
        self.tempo = self.lautstaerke = 1.0  # gelten ab der naechsten Ansage
        self._stimme = stimme_holen
        # RLock: Reisst der TV-Kanal beim Senden, meldet er das im selben Faden (verloren)
        self._lock = threading.RLock()
        self._erzeugung = threading.Lock()  # das Modell rechnet immer nur eine Ansage
        self._nr = 0
        self.aktiv: dict | None = None
        self.letzter_fehler: str | None = None
        self.faden: threading.Thread | None = None  # letzte Ansage, fuer Tests zum Abwarten
        self._ungehoert: set[str] = set()  # Bereiche, deren Ansage am TV-Kanal scheiterte

    def bereit(self) -> bool:
        return self._stimme() is not None

    def waehle_ausgabe(self, wo: str):
        """"tv" oder "geraet" (Browser, etwa ein Handy mit Kopfhoerer)."""
        with self._lock:
            ziel = {"tv": self.tv, "geraet": self.geraet}[wo]
            if ziel is not self.ausgabe:
                self._abbrechen()
                self.ausgabe = ziel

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
            # ton/versatz/beginn: was erzeugt ist, und welche Stelle davon (Bytes) um beginn anlief
            self.aktiv = {"nr": self._nr, "text": text, "bereich": bereich, "erzeugt": False,
                          "mitschnitt": mitschnitt, "beginn": None, "pausiert": False, "ton": [],
                          "versatz": 0, "rate": 24000}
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
            return b"".join(aufbereiten(stuecke, quelle.rate, self.tempo, self.lautstaerke)), quelle.rate
        finally:
            self._erzeugung.release()

    def _hoerbar(self, a: dict) -> bool:
        return not a["pausiert"] and (not a["erzeugt"] or bool(self.ausgabe.ansage_laeuft))

    def beschaeftigt(self, ausser: str | None = None) -> bool:
        """Ist eine Ansage eines anderen Bereichs noch hoerbar (wird erzeugt oder spielt am TV)? Eine
        angehaltene zaehlt mit, sie geht ja noch weiter."""
        with self._lock:
            a = self.aktiv
            if a is None or (ausser is not None and a["bereich"] == ausser):
                return False
            return a["pausiert"] or self._hoerbar(a)

    # --- Pause: mitten im Satz anhalten und dort weiterlesen ---

    def _stelle(self, a: dict) -> int:
        """Bis zu welchem Byte die laufende Ansage schon zu hoeren war."""
        if a["beginn"] is None:
            return a["versatz"]
        # Das Geraet spielt erst, wenn die Ansage ganz erzeugt ist, der Fernseher ab dem ersten Stueck
        sekunden = (self.geraet.gespielt_s if self.ausgabe is self.geraet else time.monotonic() - a["beginn"])
        gespielt = int(sekunden * a["rate"]) * 2
        return min(a["versatz"] + gespielt, sum(map(len, a["ton"])))

    def pausiere(self) -> bool:
        """True, wenn dabei eine Ansage verstummt ist, die weiter() fortsetzen kann."""
        with self._lock:
            a = self.aktiv
            if a is None or not self._hoerbar(a):
                return False
            a["versatz"], a["beginn"], a["pausiert"] = self._stelle(a), None, True
            try:
                self.ausgabe.ansage_abbruch()
            except TvFehler as e:
                log.warning("Pause nicht zugestellt: %s", e)
            return True

    def weiter(self) -> bool:
        with self._lock:
            a = self.aktiv
            if a is None or not a["pausiert"]:
                return False
            a["pausiert"] = False
            ton = b"".join(a["ton"])
            if not ton:
                return True  # noch nichts erzeugt: _lauf faengt an, sobald etwas da ist
            a["versatz"] = pause_davor(ton, a["versatz"], a["rate"])
            try:
                self.ausgabe.ansage_start(a["rate"])
                a["beginn"] = time.monotonic()
                self.ausgabe.ansage_daten(ton[a["versatz"]:])
                if a["erzeugt"]:
                    self.ausgabe.ansage_ende()
            except TvFehler as e:
                self._gescheitert(a, e)
            return True

    def _gescheitert(self, a: dict, e: Exception):
        self.letzter_fehler = str(e)
        log.warning("Ansage fehlgeschlagen: %s", e)
        if self.aktiv is a:
            if a["bereich"] is not None:
                self._ungehoert.add(a["bereich"])
            self.aktiv = None

    def verloren(self):
        """Der TV-Kanal ist abgerissen. Die Stimme rechnet schneller, als der TV spielt: Oft ist die
        Ansage schon ganz verschickt und bricht trotzdem mitten im Satz ab. Dann noch einmal lesen."""
        with self._lock:
            a = self.aktiv
            if a is None or self.ausgabe is not self.tv or a["pausiert"] or not a["erzeugt"] or a["beginn"] is None:
                return  # waehrend der Erzeugung merkt es _lauf selbst
            if self._stelle(a) < sum(map(len, a["ton"])):
                if a["bereich"] is not None:
                    self._ungehoert.add(a["bereich"])
                self.aktiv = None

    def abbrechen(self, bereich: str | None = None) -> bool:
        """True, wenn dabei wirklich etwas verstummt ist."""
        with self._lock:
            a = self.aktiv
            if a is None or (bereich is not None and a["bereich"] != bereich):
                return False
            return self._abbrechen()

    def _abbrechen(self) -> bool:
        a, self.aktiv = self.aktiv, None
        if a is None or not (a["pausiert"] or self._hoerbar(a)):
            return False
        stelle = self._stelle(a)  # vor dem Abbruch, danach weiss das Geraet es nicht mehr
        if not a["pausiert"]:
            try:
                self.ausgabe.ansage_abbruch()
            except TvFehler as e:
                log.warning("Abbruch nicht zugestellt: %s", e)
        if a["mitschnitt"] is not None:
            a["mitschnitt"].abgebrochen(stelle / 2 / a["rate"])
        return True

    def _gilt(self, nr: int) -> bool:
        return self.aktiv is not None and self.aktiv["nr"] == nr

    def _lauf(self, nr: int, text: str, stimme_name: str | None = None,
              mitschnitt: Mitschnitt | None = None):
        with self._erzeugung:
            a = self.aktiv
            if a is None or a["nr"] != nr:
                return
            stimme = self._stimme()
            if stimme is None:
                self.letzter_fehler = "Stimme noch nicht geladen"
                with self._lock:
                    if self._gilt(nr):
                        self.aktiv = None
                return
            a["rate"] = stimme.rate
            ton: list[bytes] = a["ton"]
            ganz = False
            stuecke = None
            try:
                roh = stimme.sprich(text, stimme_name) if stimme_name else stimme.sprich(text)
                stuecke = aufbereiten(roh, stimme.rate, self.tempo, self.lautstaerke)
                for pcm in stuecke:
                    with self._lock:
                        ton.append(pcm)
                        if not self._gilt(nr):
                            return
                        if a["pausiert"]:
                            continue  # weiter rechnen, nichts schicken; weiter() schickt den Rest
                        if a["beginn"] is None:
                            self.ausgabe.ansage_start(stimme.rate)
                            a["beginn"] = time.monotonic()
                            pcm = b"".join(ton)
                        self.ausgabe.ansage_daten(pcm)
                ganz = True
                with self._lock:
                    if self._gilt(nr):
                        if a["beginn"] is not None:
                            self.ausgabe.ansage_ende()
                        a["erzeugt"] = True
                self.letzter_fehler = None
            except TvFehler as e:
                with self._lock:
                    self._gescheitert(a, e)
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
                if stuecke is not None:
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
        self.pause = False
        self.letzte: dict | None = None  # die letzte Ansage, fuer "Nochmal" und die Stimme der Figur
        self._getippt: set[str] = set()  # Bereiche, deren Text beim Lesen noch wuchs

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
            self.pause = False
            self.letzte = None
            self._getippt = set()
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
            self.pause = False
        if faden is not None and faden is not threading.current_thread():
            faden.join(timeout=5)
        self.sprecher.abbrechen()
        if war is not None and notieren:
            self.notiere("aus", profil=war.name)

    def pausieren(self, an: bool):
        """Mitten im Satz anhalten und spaeter dort weiterlesen. Solange Pause ist, liest nichts Neues."""
        if self.profil is None or an == self.pause:
            return
        if an:
            self.pause, self.status = True, "Pause"
            self.sprecher.pausiere()
        else:
            self.pause, self.status = False, "liest mit"
            self.sprecher.weiter()
        self.notiere("pause", an=an)

    def nochmal(self) -> bool:
        """Die letzte Ansage noch einmal, mit der Stimme, die jetzt fuer die Figur gilt."""
        letzte, profil = self.letzte, self.profil
        if letzte is None or profil is None:
            return False
        letzte["stimme"] = stimme_fuer(profil, letzte["sprecher"])
        self.sprecher.sprich(letzte["text"], bereich=letzte["bereich"], stimme=letzte["stimme"])
        self.notiere("nochmal", text=letzte["text"])
        return True

    def tv_meldung(self, art: str, **kw):
        """Vom TV-Kanal: tv_weg nach einem Abriss, tv_da nach dem Wiederaufbau (#21)."""
        if art == "tv_weg":
            self.sprecher.verloren()
        self.notiere(art, **kw)

    def gelesen(self, bereich: str) -> str | None:
        """Der Text, der in diesem Bereich zuletzt vorgelesen wurde, solange seine Box noch steht."""
        z = self._zustaende.get(bereich)
        return z.gelesen_text if z is not None else None

    def notiere(self, art: str, **kw):
        self.verlauf.appendleft({"zeit": time.strftime("%H:%M:%S"), "art": art, **kw})

    # --- Ein Bild verarbeiten ---

    def schritt(self, rgb: np.ndarray, jpeg: bytes | None = None):
        """jpeg: dasselbe Bild, wie es vom TV kam, fuer das Protokoll."""
        profil = self.profil
        if profil is None:
            return
        if self.pause:
            self._waehrend_pause(rgb, profil)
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
            if z.kandidat_n < max(b.stabil_bilder, 2 if b.name in self._getippt else 1):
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
            bekannt = not leer and derselbe_text(text, z.gelesen_text)
            if not leer and not bekannt and self._waechst(b, z.gelesen_text, text):
                # Der Text wird getippt, das Profil weiss es nicht: nicht bei jedem Stueck von vorn
                # anfangen, sondern ab jetzt warten, bis er stillsteht.
                self._getippt.add(b.name)
                self.notiere("getippt", bereich=b.name)
                offen = offen or not b.auswahl
                continue
            if b.sprecher and not b.sprecher_im_text and not leer and not bekannt:
                name = ocr.lies(ausschnitt(rgb, b.sprecher, profil)).strip()
            if self.pause:
                return  # waehrend der Erkennung gedrueckt: Die Box kommt nach „Weiter“ dran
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
            self.letzte = {"text": text, "bereich": b.name, "sprecher": name or None, "stimme": stimme}
            self.notiere("vorgelesen", bereich=b.name, text=text, ocr_ms=ms, sprecher=name or None,
                         stimme=stimme)

    def _waechst(self, b, alt: str | None, neu: str) -> bool:
        """Steht der eben gelesene Text am Anfang des neuen, in derselben Box?"""
        alt, neu = vergleichstext(alt), vergleichstext(neu)
        return (b.auswahl is None and b.stabil_bilder < 2 and b.name not in self._getippt
                and len(alt) >= 4 and len(neu) > len(alt) and neu.startswith(alt))

    def _waehrend_pause(self, rgb: np.ndarray, profil: Profil):
        """Nur aufpassen, ob die angehaltene Box noch steht. Klickt der Spieler weiter, waere der Rest
        des alten Satzes falsch; die neue Box kommt nach der Pause von selbst dran."""
        name = (self.sprecher.aktiv or {}).get("bereich")
        b = next((x for x in profil.bereiche if x.name == name), None)
        if b is None:
            return
        z = self._zustaende.setdefault(b.name, BereichZustand())
        if box_da(rgb, b, profil):
            rechteck = auswahl_finden(rgb, b, profil) if b.auswahl else b.text
            if gleich_aussehend(fingerabdruck(rgb, rechteck, profil, b.schrift_ab), z.gelesen_fp):
                return
        self.sprecher.abbrechen(bereich=b.name)
        self._zustaende[b.name] = BereichZustand()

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
                    self.status = "Pause" if self.pause else "liest mit"
                    self.schritt(rgb, jpeg)
                    self.letzte_takt_ms = round((self.uhr() - t0) * 1000)
            except TvFehler as e:
                # Ist der Kanal weg, nennt die Fernseher-Kachel den Grund schon (#29).
                self.status = "wartet auf den Fernseher" if not self.tv.verbunden else f"Fernseher: {e}"
            except Exception as e:  # noqa: BLE001 - die Schleife darf nicht sterben
                log.exception("Fehler im Takt")
                self.status = f"Fehler: {e}"
            halt.wait(max(0.0, self.takt - (self.uhr() - t0)))
