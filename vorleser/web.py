"""Web-Oberflaeche und Schnittstelle (Muss 9). Tabelle der Pfade: docs/04-architektur.md."""
from __future__ import annotations

import ipaddress
import logging
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from .ablauf import Sprecher, Vorleser, jpeg_zu_rgb
from .galerie import Galerie, galerie_pruefen
from .klang import LAUTSTAERKE, TEMPO
from .profil import (Profil, Profilablage, auswahl_finden, ausschnitt, box_da, kante_vorschlag,
                     merkmal_vorschlag, merkmale_pruefen, mit_zuordnung, name_vorn, namensform, slug,
                     stimme_fuer, stimme_mit_grund)
from .protokoll import Protokoll
from .stimmablage import MAX_BYTES, Stimmablage, StimmFehler, als_wav
from .tv import TvFehler
from .warum import text_geht_weiter, warum_still

log = logging.getLogger(__name__)
STATIC = Path(__file__).with_name("static")
# Endungen, die es nur in Heimnetzen gibt; niemand kann darunter eine Webseite anmelden
HEIMNETZ = (".local", ".lan", ".home", ".internal", ".localhost", ".home.arpa", ".fritz.box")


def host_erlaubt(host: str, weitere: Iterable[str] = ()) -> bool:
    """Adresse, einfacher Rechnername oder Name aus dem Heimnetz, sonst nur, was in weitere steht. Eine
    fremde Seite kann ihren eigenen Namen auf die Adresse im Heimnetz zeigen lassen (DNS-Rebinding)."""
    try:
        name = (urlsplit(f"//{host}").hostname or "").rstrip(".")
    except ValueError:
        return False
    if not name:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return "." not in name or name.endswith(HEIMNETZ) or name in weitere


def herkunft_erlaubt(origin: str | None, host: str, weitere: Iterable[str] = ()) -> bool:
    """Schreibende Anfragen eines Browsers nur von der eigenen Seite. Ohne Origin ist es kein Browser."""
    if origin is None:
        return True
    try:
        teile = urlsplit(origin)
        return bool(teile.netloc) and (teile.netloc.lower() == host.lower() or teile.hostname in weitere)
    except ValueError:
        return False


class Dienst:
    """Haelt TV-Kanal, Modelle, Sprecher und Vorleser zusammen. Die Modelle laden im Hintergrund."""

    def __init__(self, tv, ablage: Profilablage, ocr_fabrik: Callable[[], object],
                 stimme_fabrik: Callable[[], object], takt: float = 1.0,
                 eingang_praefix: str = "com.webos.app.hdmi", galerie: Galerie | None = None,
                 stimmablage: Stimmablage | None = None, protokoll: Protokoll | None = None):
        self.tv = tv
        self.ablage = ablage
        self.galerie = galerie
        self.stimmablage = stimmablage
        self._ocr_fabrik, self._stimme_fabrik = ocr_fabrik, stimme_fabrik
        self.ocr = None
        self.stimme = None
        self.ladefehler: dict[str, str] = {}
        self.sprecher = Sprecher(tv, lambda: self.stimme)
        self.vorleser = Vorleser(tv, lambda: self.ocr, self.sprecher, takt=takt,
                                 eingang_praefix=eingang_praefix)
        self.vorleser.figur_gehoert = ablage.merke_figur  # wiederkehrende Figuren zaehlen (#33)
        self.protokoll = self.vorleser.protokoll = protokoll  # Text, Bild und Ton je Ansage (#42)
        if hasattr(tv, "melder"):
            tv.melder = self.vorleser.tv_meldung  # Abriss und Wiederaufbau in den Verlauf (#21)
        klang = ablage.einstellungen()
        self.sprecher.tempo, self.sprecher.lautstaerke = klang["tempo"], klang["lautstaerke"]
        self.bild: tuple[bytes, np.ndarray, float] | None = None
        self._bild_lock = threading.Lock()

    def lade_modelle(self, warten: bool = False):
        def laden():
            for name, fabrik in (("ocr", self._ocr_fabrik), ("stimme", self._stimme_fabrik)):
                t0 = time.perf_counter()
                try:
                    setattr(self, name, fabrik())
                    log.info("%s geladen in %.1f s", name, time.perf_counter() - t0)
                except Exception as e:  # noqa: BLE001 - die Oberflaeche zeigt den Fehler
                    log.exception("%s laedt nicht", name)
                    self.ladefehler[name] = f"{type(e).__name__}: {e}"
        faden = threading.Thread(target=laden, daemon=True, name="modelle")
        faden.start()
        if warten:
            faden.join()

    def hole_bild(self) -> tuple[bytes, np.ndarray, float]:
        with self._bild_lock:
            daten = self.tv.screenshot()
            self.bild = (daten, jpeg_zu_rgb(daten), time.time())
            return self.bild


def bild_lesen(ocr, rgb: np.ndarray, b, profil: Profil) -> dict:
    """Einen Bereich auf einem Bild lesen, ohne zu sprechen: Box da, Text, Figur."""
    rechteck = auswahl_finden(rgb, b, profil) if b.auswahl else b.text
    text = ocr.lies(ausschnitt(rgb, rechteck, profil)) if rechteck else ""
    name, text = name_vorn(text) if b.sprecher_im_text else ("", text)
    return {"box_da": box_da(rgb, b, profil), "text": text, "sprecher": name or None}


def _profil_aus(daten: dict, pid: str = "entwurf") -> Profil:
    try:
        return Profil.aus_dict(pid, daten)
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, f"Profil ungueltig: {e}") from e


def erzeuge_app(dienst: Dienst, hosts: Iterable[str] = ()) -> FastAPI:
    """hosts: weitere Namen, unter denen die Oberflaeche erreichbar ist (VORLESER_HOSTS)."""
    hosts = {h.strip().lower() for h in hosts if h.strip()}
    app = FastAPI(title="spiel-vorleser", docs_url=None, redoc_url=None)
    app.state.dienst = dienst
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def zugang_und_cache(request: Request, call_next):
        # Ohne Cache-Control haelt der Browser app.js nach einem Update fest, und die Seite passt
        # nicht mehr zum Dienst (15.12.2026, #33). no-cache fragt per ETag nach, meist nur 304.
        host = request.headers.get("host", "")
        if not host_erlaubt(host, hosts):
            return JSONResponse({"detail": f"Unbekannter Name {host!r}. Die IP-Adresse nehmen oder den Namen "
                                           "in VORLESER_HOSTS eintragen"}, 403)
        if request.method not in ("GET", "HEAD") and not herkunft_erlaubt(request.headers.get("origin"), host, hosts):
            return JSONResponse({"detail": "Anfrage von einer fremden Webseite"}, 403)
        antwort = await call_next(request)
        if request.url.path.startswith("/static/"):
            antwort.headers["Cache-Control"] = "no-cache"
        return antwort

    def brauche_bild():
        if dienst.bild is None:
            raise HTTPException(409, "Erst einen Screenshot holen")
        return dienst.bild

    @app.get("/")
    def seite():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    def klang_stand() -> dict:
        s = dienst.sprecher
        return {"tempo": s.tempo, "lautstaerke": s.lautstaerke,
                "ausgabe": "geraet" if s.ausgabe is s.geraet else "tv", "hoert_jemand": s.geraet.hoert_jemand,
                **s.geraet.stand()}

    def weg_seit() -> int | None:
        seit = getattr(dienst.tv, "weg_seit", None)
        return None if seit is None else round(time.monotonic() - seit)

    def letzte_ansage() -> dict | None:
        v = dienst.vorleser
        if v.letzte is None or v.profil is None:
            return None
        return {**v.letzte, "stimme": stimme_fuer(v.profil, v.letzte["sprecher"])
                or getattr(dienst.stimme, "standard", None)}

    @app.get("/api/zustand")
    def zustand():
        v = dienst.vorleser
        return {
            "aktiv": {"id": v.profil.id, "name": v.profil.name,
                      "bereiche": [{"name": b.name, "an": b.name not in v.abgeschaltet}
                                   for b in v.profil.bereiche]} if v.profil else None,
            "status": v.status,
            "takt_ms": v.letzte_takt_ms,
            "pause": v.pause,
            "letzte": letzte_ansage(),
            "klang": klang_stand(),
            "spricht": bool(dienst.sprecher.ausgabe.ansage_laeuft),
            "tv": {"verbunden": bool(dienst.tv.verbunden), "fehler": dienst.tv.letzter_fehler,
                   "stumm": bool(dienst.tv.stumm),
                   "weg_grund": getattr(dienst.tv, "weg_grund", None), "weg_seit_s": weg_seit()},
            "modelle": {"ocr": dienst.ocr is not None, "stimme": dienst.stimme is not None,
                        "fehler": dienst.ladefehler},
            "stimmfehler": dienst.sprecher.letzter_fehler,
            "stimmen": list(getattr(dienst.stimme, "namen", []) or []),
            "bild": {"zeit": dienst.bild[2], "breite": int(dienst.bild[1].shape[1]),
                     "hoehe": int(dienst.bild[1].shape[0])} if dienst.bild else None,
            "verlauf": list(v.verlauf),
        }

    @app.post("/api/screenshot")
    def screenshot():
        try:
            _, rgb, zeit = dienst.hole_bild()
        except TvFehler as e:
            raise HTTPException(502, str(e)) from e
        return {"zeit": zeit, "breite": int(rgb.shape[1]), "hoehe": int(rgb.shape[0])}

    @app.get("/api/screenshot.jpg")
    def screenshot_bild():
        daten, _, _ = brauche_bild()
        return Response(daten, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/profile")
    def profile():
        aktiv = dienst.vorleser.profil.id if dienst.vorleser.profil else None
        return [{"id": p.id, "name": p.name, "aktiv": p.id == aktiv} for p in dienst.ablage.liste()]

    @app.get("/api/profile/{pid}")
    def profil_lesen(pid: str):
        try:
            p = dienst.ablage.lade(pid)
        except (FileNotFoundError, ValueError) as e:
            raise HTTPException(404, f"Profil {pid} nicht gefunden") from e
        return {"id": p.id, **p.als_dict()}

    @app.put("/api/profile/{pid}")
    def profil_speichern(pid: str, daten: dict = Body(...)):
        if pid == "neu":
            pid = slug(daten.get("name") or "")
            if pid == "neu" or dienst.ablage.gibt_es(pid):
                raise HTTPException(409, f"Ein Profil {pid!r} gibt es schon. Bitte einen anderen Namen, "
                                         "oder das vorhandene oben auswählen und ändern")
        p = _profil_aus(daten, pid)
        try:
            dienst.ablage.speichere(p)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        if dienst.vorleser.profil and dienst.vorleser.profil.id == p.id:
            # geaenderte Bereiche sofort verwenden, mit der Stimmzuordnung aus der Oberflaeche (#33)
            dienst.vorleser.an(mit_zuordnung(p, dienst.ablage.stimmzuordnung(p.id)),
                               dienst.ablage.abgeschaltet(p.id))
        return {"id": p.id, **p.als_dict()}

    @app.post("/api/merkmal")
    def merkmal(daten: dict = Body(...)):
        _, rgb, _ = brauche_bild()
        profil = Profil(id="entwurf", name="", aufloesung=list(daten.get("aufloesung") or rgb.shape[1::-1]))
        vorschlag = kante_vorschlag if daten.get("art") == "kante" else merkmal_vorschlag
        try:
            return vorschlag(rgb, [int(round(v)) for v in daten["rechteck"]], profil)
        except (ValueError, KeyError) as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/pruefen")
    def pruefen(daten: dict = Body(...)):
        _, rgb, _ = brauche_bild()
        profil = _profil_aus(daten.get("profil") or {})
        if dienst.ocr is None:
            raise HTTPException(503, dienst.ladefehler.get("ocr", "Texterkennung laedt noch"))
        bereiche = []
        for b in profil.bereiche:
            t0 = time.perf_counter()
            bereiche.append({"name": b.name, "merkmale": merkmale_pruefen(rgb, b, profil),
                             **bild_lesen(dienst.ocr, rgb, b, profil),
                             "ocr_ms": round((time.perf_counter() - t0) * 1000)})
            if b.auswahl is None:
                bereiche[-1]["geht_weiter"] = text_geht_weiter(dienst.ocr, rgb, b, profil, bereiche[-1]["text"])
        return {"bereiche": bereiche}

    @app.post("/api/warum")
    def warum():
        """Warum ist gerade nichts zu hoeren? Holt ein frisches Bild und prueft der Reihe nach alles,
        was das Vorlesen aufhaelt. Spricht nichts."""
        return warum_still(dienst)

    # --- Galerie je Spiel (Issue #23) ---

    def brauche_galerie() -> Galerie:
        if dienst.galerie is None:
            raise HTTPException(503, "Keine Galerie eingerichtet (VORLESER_GALERIE)")
        return dienst.galerie

    def galerie_fehler(e: Exception) -> HTTPException:
        return HTTPException(404 if isinstance(e, FileNotFoundError) else 422, str(e))

    @app.get("/api/galerie/{pid}")
    def galerie_liste(pid: str):
        try:
            return {"id": pid, "eintraege": brauche_galerie().liste(pid)}
        except ValueError as e:
            raise galerie_fehler(e) from e

    @app.post("/api/galerie/{pid}")
    def galerie_speichern(pid: str, daten: dict = Body(...)):
        """Legt den aktuellen Screenshot in die Galerie. Fuer ein ungespeichertes Profil nimmt die
        Oberflaeche die ID, die es beim Speichern bekommt (slug des Namens)."""
        g = brauche_galerie()
        jpeg_daten, _, _ = brauche_bild()
        try:
            eintrag = g.speichere(pid, jpeg_daten, daten.get("erwartet"), (daten.get("notiz") or "").strip())
        except ValueError as e:
            raise galerie_fehler(e) from e
        return {"id": pid, "eintrag": eintrag}

    @app.put("/api/galerie/{pid}/{bild}")
    def galerie_aendern(pid: str, bild: str, daten: dict = Body(...)):
        try:
            return brauche_galerie().aendere(pid, bild, daten.get("erwartet"))
        except (ValueError, FileNotFoundError) as e:
            raise galerie_fehler(e) from e

    @app.delete("/api/galerie/{pid}/{bild}")
    def galerie_loeschen(pid: str, bild: str):
        try:
            brauche_galerie().loesche(pid, bild)
        except (ValueError, FileNotFoundError) as e:
            raise galerie_fehler(e) from e
        return {"geloescht": bild}

    @app.get("/api/galerie/{pid}/{bild}")
    def galerie_bild(pid: str, bild: str, klein: bool = False):
        g = brauche_galerie()
        try:
            daten = g.vorschau(pid, bild) if klein else g.bildpfad(pid, bild).read_bytes()
        except (ValueError, FileNotFoundError) as e:
            raise galerie_fehler(e) from e
        return Response(daten, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})

    @app.post("/api/galerie/{pid}/{bild}/laden")
    def galerie_laden(pid: str, bild: str):
        """Macht ein Galeriebild zum aktuellen Screenshot, um darauf Merkmale aufzuziehen."""
        try:
            daten = brauche_galerie().bildpfad(pid, bild).read_bytes()
        except (ValueError, FileNotFoundError) as e:
            raise galerie_fehler(e) from e
        with dienst._bild_lock:
            dienst.bild = (daten, jpeg_zu_rgb(daten), time.time())
            rgb = dienst.bild[1]
        return {"breite": int(rgb.shape[1]), "hoehe": int(rgb.shape[0])}

    @app.post("/api/galerie/{pid}/pruefen")
    def galerie_pruefen_api(pid: str, daten: dict = Body(...)):
        """Ordnet alle Galeriebilder mit dem mitgeschickten (ungespeicherten) Profil ein, ohne OCR."""
        g = brauche_galerie()
        profil = _profil_aus(daten.get("profil") or {})
        try:
            eintraege = g.liste(pid)
            ergebnis = galerie_pruefen(profil, eintraege,
                                       lambda b: jpeg_zu_rgb(g.bildpfad(pid, b).read_bytes()))
        except (ValueError, FileNotFoundError) as e:
            raise galerie_fehler(e) from e
        return {"id": pid, "bilder": ergebnis, "falsch": sum(not x["richtig"] for x in ergebnis)}

    @app.post("/api/probe")
    def probe(daten: dict = Body(...)):
        text = (daten.get("text") or "").strip()
        if not text:
            raise HTTPException(422, "Kein Text")
        if dienst.stimme is None:
            raise HTTPException(503, dienst.ladefehler.get("stimme", "Stimme laedt noch"))
        stimme = (daten.get("stimme") or "").strip() or None
        dienst.sprecher.sprich(text[:1000], stimme=stimme)
        dienst.vorleser.notiere("probe", text=text[:1000], stimme=stimme)
        return {"ok": True}

    @app.post("/api/still")
    def still():
        return {"abgebrochen": dienst.sprecher.abbrechen()}

    @app.post("/api/pause")
    def pause(daten: dict = Body(...)):
        dienst.vorleser.pausieren(bool(daten.get("an")))
        return {"pause": dienst.vorleser.pause}

    @app.post("/api/nochmal")
    def nochmal():
        if not dienst.vorleser.nochmal():
            raise HTTPException(409, "Es wurde noch nichts vorgelesen")
        return {"ok": True}

    @app.post("/api/klang")
    def klang(daten: dict = Body(...)):
        """{"tempo": 0.7-1.5, "lautstaerke": 0.3-2.0} bleiben ueber Neustarts und gelten ab der naechsten
        Ansage. {"ausgabe": "tv" | "geraet"} gilt sofort und bis zum Neustart: Danach spricht wieder der
        Fernseher, sonst bliebe es nach einem Stromausfall ohne erkennbaren Grund still."""
        werte = {}
        for name, (von, bis) in (("tempo", TEMPO), ("lautstaerke", LAUTSTAERKE)):
            if name in daten:
                wert = daten[name]
                if isinstance(wert, bool) or not isinstance(wert, (int, float)) or not von <= wert <= bis:
                    raise HTTPException(422, f"{name} zwischen {von} und {bis}")
                werte[name] = round(float(wert), 2)
        if "ausgabe" in daten and daten["ausgabe"] not in ("tv", "geraet"):
            raise HTTPException(422, "ausgabe ist tv oder geraet")
        if werte:
            dienst.ablage.merke_einstellungen(werte)
            for name, wert in werte.items():
                setattr(dienst.sprecher, name, wert)
        if "ausgabe" in daten:
            dienst.sprecher.waehle_ausgabe(daten["ausgabe"])
        return klang_stand()

    @app.get("/api/mithoeren")
    def mithoeren(nr: int = 0, gilt: bool = False):
        """Lange Abfrage der Seite, die statt des Fernsehers spricht: kommt bei einer neuen oder
        abgebrochenen Ansage zurueck, sonst nach 5 s."""
        return dienst.sprecher.geraet.warte(nr, gilt)

    @app.get("/api/mithoeren/{nr}.wav")
    def mithoeren_ton(nr: int):
        ton = dienst.sprecher.geraet.ton(nr)
        if ton is None:
            raise HTTPException(404, "Diese Ansage ist schon vorbei")
        return Response(als_wav(*ton), media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.post("/api/tv/pruefen")
    def tv_pruefen():
        """Verbindung zum Fernseher aufbauen und fragen, was vorne laeuft. Kein Ton, kein Bild."""
        try:
            app_id = dienst.tv.vordergrund()
        except TvFehler as e:
            return {"ok": False, "grund": str(e)}
        return {"ok": True, "app": app_id, "eingang": app_id.startswith(dienst.vorleser.eingang_praefix)}

    @app.post("/api/an")
    def an(daten: dict = Body(...)):
        try:
            p = dienst.ablage.lade_zum_lesen(daten["id"])
        except (FileNotFoundError, ValueError, KeyError) as e:
            raise HTTPException(404, "Profil nicht gefunden") from e
        dienst.vorleser.an(p, dienst.ablage.abgeschaltet(p.id))
        return {"aktiv": {"id": p.id, "name": p.name}}

    @app.post("/api/bereich")
    def bereich_schalten(daten: dict = Body(...)):
        """Einen Bereich eines Profils an- oder abschalten, etwa die Antworten bei Zelda (#25).
        Gilt sofort, wenn das Profil aktiv ist, und bleibt ueber Neustarts (profile/schalter.json)."""
        try:
            p = dienst.ablage.lade(daten["id"])
            name, an = str(daten["bereich"]), bool(daten["an"])
        except (FileNotFoundError, ValueError, KeyError) as e:
            raise HTTPException(404, "Profil nicht gefunden") from e
        if name not in {b.name for b in p.bereiche}:
            raise HTTPException(404, f"Bereich {name!r} gibt es im Profil nicht")
        aus = dienst.ablage.schalte(p.id, name, an)
        v = dienst.vorleser
        if v.profil and v.profil.id == p.id:
            v.bereich_schalten(name, an)
        v.notiere("bereich", profil=p.name, bereich=name, an=an)
        return {"id": p.id, "abgeschaltet": sorted(aus)}

    # --- Stimmen je Figur (Issue #33). Anforderungen an Proben: docs/05-stimmen.md ---

    def brauche_stimmablage() -> Stimmablage:
        if dienst.stimmablage is None:
            raise HTTPException(503, "Keine Stimmablage eingerichtet")
        return dienst.stimmablage

    def brauche_stimme():
        if dienst.stimme is None:
            raise HTTPException(503, dienst.ladefehler.get("stimme", "Stimme laedt noch"))
        return dienst.stimme

    def profil_oder_404(pid: str) -> Profil:
        try:
            return dienst.ablage.lade(pid)
        except (FileNotFoundError, ValueError) as e:
            raise HTTPException(404, f"Profil {pid} nicht gefunden") from e

    def laufendes_profil_auffrischen():
        """Nach einer Aenderung an Stimmen oder Zuordnung gilt sie sofort, ohne neu anzufangen."""
        aktiv = dienst.vorleser.profil
        if aktiv is None:
            return
        try:
            dienst.vorleser.profil_tauschen(dienst.ablage.lade_zum_lesen(aktiv.id))
        except (FileNotFoundError, ValueError):
            pass  # ein Profil, das nicht (mehr) gespeichert ist, behaelt seine Stimmen

    @app.get("/api/stimmen")
    def stimmen_liste():
        geladen = set(getattr(dienst.stimme, "namen", []) or [])
        liste = brauche_stimmablage().liste()
        for s in liste:
            s["geladen"] = s["name"] in geladen
        return {"stimmen": liste, "bereit": dienst.stimme is not None,
                "standard": getattr(dienst.stimme, "standard", None)}

    @app.post("/api/stimmen/{name}")
    async def stimme_hochladen(name: str, request: Request):
        """Eigene Stimme hochladen oder ersetzen. Rumpf: WAV 16 bit (der Browser wandelt um)."""
        ablage = brauche_stimmablage()
        stimme = brauche_stimme()
        daten = bytearray()
        async for stueck in request.stream():  # nicht erst alles in den Speicher und dann messen
            daten += stueck
            if len(daten) > MAX_BYTES:
                raise HTTPException(413, f"Datei zu gross (hoechstens {MAX_BYTES // 1024} KB)")
        laden = (lambda pfad: stimme.lade(name, pfad)) if hasattr(stimme, "lade") else None
        try:
            info = await run_in_threadpool(ablage.speichere, name, bytes(daten), laden)
        except StimmFehler as e:
            raise HTTPException(422, str(e)) from e
        laufendes_profil_auffrischen()
        dienst.vorleser.notiere("stimme", name=name, sekunden=info["sekunden"], neu=True)
        return info

    @app.delete("/api/stimmen/{name}")
    def stimme_loeschen(name: str):
        ablage = brauche_stimmablage()
        try:
            ablage.loesche(name)
        except FileNotFoundError as e:
            raise HTTPException(404, str(e)) from e
        except StimmFehler as e:
            raise HTTPException(422, str(e)) from e
        if dienst.stimme is not None and hasattr(dienst.stimme, "entferne"):
            dienst.stimme.entferne(name)
        dienst.ablage.stimme_entfernt(name)
        laufendes_profil_auffrischen()
        dienst.vorleser.notiere("stimme", name=name, neu=False)
        return {"geloescht": name}

    @app.get("/api/stimmen/{name}/probe.wav")
    def stimme_probe(name: str, text: str = "Hallo! Schön, dass du da bist. Wollen wir zusammen weiterspielen?"):
        """Die Stimme im Browser anhoeren; der TV bleibt still."""
        stimme = brauche_stimme()
        if name not in (getattr(stimme, "namen", []) or []):
            raise HTTPException(404, f"Stimme {name!r} ist nicht geladen")
        text = text.strip()[:300] or "Hallo!"
        try:
            pcm, rate = dienst.sprecher.erzeuge(text, name)
        except TimeoutError as e:
            raise HTTPException(409, str(e)) from e
        return Response(als_wav(pcm, rate), media_type="audio/wav", headers={"Cache-Control": "no-store"})

    def zuordnung_daten(pid: str) -> dict:
        roh = profil_oder_404(pid)
        eigen = dienst.ablage.stimmzuordnung(pid)
        p = mit_zuordnung(roh, eigen)
        dienst_standard = getattr(dienst.stimme, "standard", None)
        eigen_formen = {namensform(k): v for k, v in eigen["figuren"].items()}
        zeilen: dict[str, dict] = {}

        def zeile(name: str, anzahl: int = 0, zuletzt: str | None = None):
            form = namensform(name)
            if not form or form in zeilen:
                return
            stimme, grund = stimme_mit_grund(p, name)
            zeilen[form] = {"name": name, "anzahl": anzahl, "zuletzt": zuletzt,
                            "eigen": eigen_formen.get(form),
                            "stimme": stimme or dienst_standard,
                            "grund": "eigen" if form in eigen_formen else (grund or "dienst")}

        for e in dienst.ablage.gehoerte_figuren(pid):
            zeile(e["name"], e["anzahl"], e.get("zuletzt"))
        for name in list(eigen["figuren"]) + list((roh.stimmen.figuren if roh.stimmen else {})):
            zeile(name)
        return {
            "id": pid, "name": roh.name,
            "standard": (p.stimmen.standard if p.stimmen else None) or dienst_standard,
            "standard_eigen": eigen["standard"],
            "standard_profil": roh.stimmen.standard if roh.stimmen else None,
            "figuren": list(zeilen.values()),
            "muster": [{"muster": m, "stimme": s} for m, s in (p.stimmen.muster.items() if p.stimmen else [])],
        }

    @app.get("/api/zuordnung/{pid}")
    def zuordnung(pid: str):
        return zuordnung_daten(pid)

    @app.post("/api/zuordnung/{pid}")
    def zuordnen(pid: str, daten: dict = Body(...)):
        """{"figur": Name, "stimme": Name oder null} oder {"standard": true, "stimme": ...}.
        null heisst: keine eigene Zuordnung, es gilt wieder das Profil."""
        p = profil_oder_404(pid)
        stimme = (daten.get("stimme") or "").strip() or None
        if stimme is not None and stimme not in brauche_stimmablage().namen():
            raise HTTPException(422, f"Stimme {stimme!r} gibt es nicht")
        try:
            dienst.ablage.ordne_zu(pid, figur=daten.get("figur"), stimme=stimme,
                                   standard=bool(daten.get("standard")))
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        laufendes_profil_auffrischen()
        dienst.vorleser.notiere("zuordnung", profil=p.name, figur=None if daten.get("standard") else daten.get("figur"),
                                stimme=stimme)
        return zuordnung_daten(pid)

    # --- Protokoll der Ansagen: nachsehen und nachspielen (Issue #42) ---

    def brauche_protokoll() -> Protokoll:
        if dienst.protokoll is None:
            raise HTTPException(503, "Das Protokoll ist abgeschaltet (VORLESER_PROTOKOLL_TAGE=0)")
        return dienst.protokoll

    def aus_protokoll(hole: Callable):
        try:
            return hole(brauche_protokoll())
        except FileNotFoundError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/api/protokoll")
    def protokoll_liste(tag: str = "", profil: str = "", suche: str = "", ab: int = 0, anzahl: int = 50):
        """Ansagen, die neueste zuerst, seitenweise. Ohne tag alle Tage."""
        p = brauche_protokoll()
        treffer = aus_protokoll(lambda x: x.liste(tag or None, profil or None, suche))
        ab = max(0, ab)
        return {"tage": p.tagesliste(), "treffer": len(treffer), **p.stand(),
                "ansagen": treffer[ab:ab + min(max(1, anzahl), 500)]}

    @app.get("/api/protokoll/{kennung}/bild.jpg")
    def protokoll_bild(kennung: str, klein: bool = False):
        daten = aus_protokoll(lambda x: x.vorschau(kennung) if klein else x.datei(kennung, ".jpg").read_bytes())
        return Response(daten, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/protokoll/{kennung}/ton.wav")
    def protokoll_ton(kennung: str):
        """Was wirklich zum TV ging."""
        return FileResponse(aus_protokoll(lambda x: x.datei(kennung, ".wav")), media_type="audio/wav")

    @app.get("/api/protokoll/{kennung}/neu.wav")
    def protokoll_neu_sprechen(kennung: str, stimme: str = "", text: str = ""):
        """Denselben Text noch einmal sprechen, im Browser statt am TV. Ohne stimme die von damals,
        mit text ein anderer Wortlaut, etwa der neu gelesene."""
        e = aus_protokoll(lambda x: x.eintrag(kennung))
        quelle = brauche_stimme()
        wahl = stimme.strip() or e.get("stimme")
        if stimme.strip() and wahl not in (getattr(quelle, "namen", []) or []):
            raise HTTPException(404, f"Stimme {wahl!r} ist nicht geladen")
        try:
            pcm, rate = dienst.sprecher.erzeuge(text.strip()[:1000] or e["text"], wahl)
        except TimeoutError as err:
            raise HTTPException(409, str(err)) from err
        return Response(als_wav(pcm, rate), media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.post("/api/protokoll/{kennung}/lesen")
    def protokoll_neu_lesen(kennung: str):
        """Das Bild mit dem heutigen Profil und der heutigen Texterkennung neu lesen. Spricht nichts."""
        e = aus_protokoll(lambda x: x.eintrag(kennung))
        daten = aus_protokoll(lambda x: x.datei(kennung, ".jpg").read_bytes())
        profil = profil_oder_404(e["profil"])
        b = next((b for b in profil.bereiche if b.name == e["bereich"]), None)
        if b is None:
            raise HTTPException(404, f"Bereich {e['bereich']!r} gibt es im Profil nicht mehr")
        if dienst.ocr is None:
            raise HTTPException(503, dienst.ladefehler.get("ocr", "Texterkennung laedt noch"))
        neu = bild_lesen(dienst.ocr, jpeg_zu_rgb(daten), b, profil)
        return {**neu, "gleich": neu["box_da"] and neu["text"] == e["text"]}

    @app.post("/api/protokoll/{kennung}/galerie")
    def protokoll_in_galerie(kennung: str, daten: dict = Body(...)):
        """Das Bild in die Galerie des Spiels legen, dort ueberlebt es das Aufraeumen. box: true =
        richtig vorgelesen, false = hier haette nichts vorgelesen werden sollen."""
        e = aus_protokoll(lambda x: x.eintrag(kennung))
        jpeg = aus_protokoll(lambda x: x.datei(kennung, ".jpg").read_bytes())
        erwartet = None
        if daten.get("box"):
            # Frage und Antworten stehen oft zugleich auf dem Bild: dann beide Bereiche eintragen
            profil, rgb = profil_oder_404(e["profil"]), jpeg_zu_rgb(jpeg)
            namen = [b.name for b in profil.bereiche if b.name == e["bereich"] or box_da(rgb, b, profil)]
            erwartet = namen if len(namen) > 1 else e["bereich"]
        try:
            eintrag = brauche_galerie().speichere(e["profil"], jpeg, erwartet, f"aus dem Protokoll, {kennung}")
        except ValueError as err:
            raise galerie_fehler(err) from err
        return {"id": e["profil"], "eintrag": eintrag}

    @app.post("/api/aus")
    def aus():
        dienst.vorleser.aus()
        return {"aktiv": None}

    return app
