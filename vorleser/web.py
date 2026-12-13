"""Web-Oberflaeche und Schnittstelle (Muss 9). Tabelle der Pfade: docs/04-architektur.md."""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .ablauf import Sprecher, Vorleser, jpeg_zu_rgb
from .profil import (Profil, Profilablage, ausschnitt, box_da, merkmal_vorschlag, merkmale_pruefen,
                     slug)
from .tv import TvFehler

log = logging.getLogger(__name__)
STATIC = Path(__file__).with_name("static")


class Dienst:
    """Haelt TV-Kanal, Modelle, Sprecher und Vorleser zusammen. Die Modelle laden im Hintergrund."""

    def __init__(self, tv, ablage: Profilablage, ocr_fabrik: Callable[[], object],
                 stimme_fabrik: Callable[[], object], takt: float = 1.0,
                 eingang_praefix: str = "com.webos.app.hdmi"):
        self.tv = tv
        self.ablage = ablage
        self._ocr_fabrik, self._stimme_fabrik = ocr_fabrik, stimme_fabrik
        self.ocr = None
        self.stimme = None
        self.ladefehler: dict[str, str] = {}
        self.sprecher = Sprecher(tv, lambda: self.stimme)
        self.vorleser = Vorleser(tv, lambda: self.ocr, self.sprecher, takt=takt,
                                 eingang_praefix=eingang_praefix)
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


def _profil_aus(daten: dict, pid: str = "entwurf") -> Profil:
    try:
        return Profil.aus_dict(pid, daten)
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, f"Profil ungueltig: {e}") from e


def erzeuge_app(dienst: Dienst) -> FastAPI:
    app = FastAPI(title="spiel-vorleser", docs_url=None, redoc_url=None)
    app.state.dienst = dienst
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    def brauche_bild():
        if dienst.bild is None:
            raise HTTPException(409, "Erst einen Screenshot holen")
        return dienst.bild

    @app.get("/")
    def seite():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/zustand")
    def zustand():
        v = dienst.vorleser
        return {
            "aktiv": {"id": v.profil.id, "name": v.profil.name} if v.profil else None,
            "status": v.status,
            "takt_ms": v.letzte_takt_ms,
            "spricht": bool(dienst.tv.ansage_laeuft),
            "tv": {"verbunden": bool(dienst.tv.verbunden), "fehler": dienst.tv.letzter_fehler,
                   "stumm": bool(dienst.tv.stumm)},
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
        p = _profil_aus(daten, pid)
        try:
            dienst.ablage.speichere(p)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        if dienst.vorleser.profil and dienst.vorleser.profil.id == p.id:
            dienst.vorleser.an(p)  # geaenderte Bereiche sofort verwenden
        return {"id": p.id, **p.als_dict()}

    @app.post("/api/merkmal")
    def merkmal(daten: dict = Body(...)):
        _, rgb, _ = brauche_bild()
        profil = Profil(id="entwurf", name="", aufloesung=list(daten.get("aufloesung") or rgb.shape[1::-1]))
        try:
            return merkmal_vorschlag(rgb, [int(round(v)) for v in daten["rechteck"]], profil)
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
            text = dienst.ocr.lies(ausschnitt(rgb, b.text, profil))
            bereiche.append({"name": b.name, "merkmale": merkmale_pruefen(rgb, b, profil),
                             "box_da": box_da(rgb, b, profil), "text": text,
                             "ocr_ms": round((time.perf_counter() - t0) * 1000)})
        return {"bereiche": bereiche}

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

    @app.post("/api/an")
    def an(daten: dict = Body(...)):
        try:
            p = dienst.ablage.lade(daten["id"])
        except (FileNotFoundError, ValueError, KeyError) as e:
            raise HTTPException(404, "Profil nicht gefunden") from e
        dienst.vorleser.an(p)
        return {"aktiv": {"id": p.id, "name": p.name}}

    @app.post("/api/aus")
    def aus():
        dienst.vorleser.aus()
        return {"aktiv": None}

    return app
