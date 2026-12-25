"""Startet den Vorleser mit Web-Oberflaeche.

    python -m vorleser

Einstellungen per Umgebung (Standard in Klammern):
    VORLESER_TV           SSH-Ziel des Fernsehers, etwa root@192.168.0.50 (Pflicht; sonst aus .env)
    VORLESER_TON          an | aus; aus = Ansagen nur zaehlen, nichts am TV abspielen (an)
    VORLESER_PORT         Port der Web-Oberflaeche (8770)
    VORLESER_HOSTS        weitere Namen der Web-Oberflaeche, mit Komma getrennt; IP-Adressen, einfache
                          Rechnernamen und Heimnetz-Namen (.local, .fritz.box, ...) gehen immer (leer)
    VORLESER_PROFILE      Ordner der Spielprofile (<repo>/profile)
    VORLESER_GALERIE      Ordner der Galerien je Spiel, testdaten/<profil>/ (<repo>/testdaten)
    VORLESER_STIMMEN      Ordner der Stimmvorlagen, je Datei <name>.wav eine Stimme (<repo>/stimmen)
    VORLESER_STANDARDSTIMME  Stimme, wenn das Profil keine festlegt (mann)
    VORLESER_EIGENE_STIMMEN  Ordner fuer Stimmen aus der Web-Oberflaeche, gitignored (<repo>/eigene-stimmen)
    VORLESER_PROTOKOLL    Ordner fuer Text, Bild und Ton jeder Ansage, dazu tv.log (TV-Kanal und
                          Fehlerausgabe des Helfers, rotierend 1 MB x 5), gitignored; leer = beides aus
                          (<repo>/protokoll)
    VORLESER_PROTOKOLL_TAGE  so viele Tage vor heute bleiben stehen; 0 = kein Protokoll (7)
    VORLESER_PROTOKOLL_MB    darueber gehen die aeltesten Tage zuerst (2000)
    VORLESER_TAKT         Sekunden je Screenshot (1.0)
    VORLESER_EINGANG      Vorlesen nur, wenn die Vordergrund-App so beginnt; leer = immer
                          (com.webos.app.hdmi)
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from pathlib import Path

import uvicorn

from .galerie import Galerie
from .profil import Profilablage
from .protokoll import Protokoll
from .stimmablage import Stimmablage
from .tv import TvKanal
from .web import Dienst, erzeuge_app

REPO = Path(__file__).resolve().parent.parent
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def protokoll_einrichten(ordner: Path | None) -> Path | None:
    """TV-Kanal und Fehlerausgabe des Helfers zusaetzlich in <ordner>/tv.log, rotierend (#21).

    Das Container-Log geht bei jedem Neuaufbau verloren; die Datei bleibt im eingehaengten Ordner."""
    if ordner is None:
        return None
    try:
        ordner.mkdir(parents=True, exist_ok=True)
        datei = ordner / "tv.log"
        handler = logging.handlers.RotatingFileHandler(datei, maxBytes=1_000_000, backupCount=5,
                                                       encoding="utf-8")
    except OSError as e:
        logging.getLogger(__name__).warning("Protokoll %s nicht beschreibbar: %s", ordner, e)
        return None
    handler.setFormatter(logging.Formatter(FORMAT))
    logging.getLogger("vorleser.tv").addHandler(handler)
    return datei


def aus_env_datei(name: str, datei: Path = REPO / ".env") -> str | None:
    """Wert aus der Umgebung, sonst aus <repo>/.env (Vorlage: .env.example). Im Container setzt
    docker compose die Umgebung aus derselben Datei."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        for zeile in datei.read_text(encoding="utf-8").splitlines():
            schluessel, _, wert = zeile.partition("=")
            if schluessel.strip() == name and wert.strip():
                return wert.split("#")[0].strip().strip('"')
    except FileNotFoundError:
        pass
    return None


def protokoll_aus_umgebung() -> Protokoll | None:
    """None, wenn abgeschaltet: VORLESER_PROTOKOLL leer oder VORLESER_PROTOKOLL_TAGE=0. Ein leerer Pfad
    waere der Arbeitsordner, und dort loeschte das Aufraeumen Ordner mit Datum als Name."""
    ordner = os.environ.get("VORLESER_PROTOKOLL", str(REPO / "protokoll"))
    tage = int(os.environ.get("VORLESER_PROTOKOLL_TAGE") or 7)
    if not ordner or tage <= 0:
        return None
    return Protokoll(Path(ordner), tage, int(os.environ.get("VORLESER_PROTOKOLL_MB") or 2000))


def main():
    logging.basicConfig(level=logging.INFO, format=FORMAT)
    ordner = os.environ.get("VORLESER_PROTOKOLL", str(REPO / "protokoll"))
    protokoll_einrichten(Path(ordner) if ordner else None)
    stimmen = Path(os.environ.get("VORLESER_STIMMEN", REPO / "stimmen"))
    eigene_stimmen = Path(os.environ.get("VORLESER_EIGENE_STIMMEN", REPO / "eigene-stimmen"))
    standardstimme = os.environ.get("VORLESER_STANDARDSTIMME", "mann")

    def ocr_fabrik():
        from .ocr import Texterkennung
        return Texterkennung()

    def stimme_fabrik():
        from .stimme import PocketStimme
        return PocketStimme(stimmen, standardstimme, eigene_stimmen)

    tv_ziel = aus_env_datei("VORLESER_TV")
    if not tv_ziel:
        sys.exit("VORLESER_TV fehlt: .env aus .env.example anlegen und das SSH-Ziel des TVs eintragen")
    tv = TvKanal(tv_ziel,
                 stumm=os.environ.get("VORLESER_TON", "an").lower() in ("aus", "0", "nein"))
    protokoll = protokoll_aus_umgebung()
    dienst = Dienst(tv, Profilablage(Path(os.environ.get("VORLESER_PROFILE", REPO / "profile"))),
                    ocr_fabrik, stimme_fabrik, takt=float(os.environ.get("VORLESER_TAKT", "1.0")),
                    eingang_praefix=os.environ.get("VORLESER_EINGANG", "com.webos.app.hdmi"),
                    galerie=Galerie(Path(os.environ.get("VORLESER_GALERIE", REPO / "testdaten"))),
                    stimmablage=Stimmablage(stimmen, eigene_stimmen), protokoll=protokoll)
    dienst.lade_modelle()
    try:
        app = erzeuge_app(dienst, os.environ.get("VORLESER_HOSTS", "").split(","))
        uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("VORLESER_PORT", "8770")), log_level="warning")
    finally:
        dienst.vorleser.aus()
        tv.schliessen()
        if protokoll is not None:
            protokoll.warte()


if __name__ == "__main__":
    main()
