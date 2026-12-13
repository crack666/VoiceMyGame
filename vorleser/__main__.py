"""Startet den Vorleser mit Web-Oberflaeche.

    python -m vorleser

Einstellungen per Umgebung (Standard in Klammern):
    VORLESER_TV           SSH-Ziel des Fernsehers (root@192.168.178.59)
    VORLESER_TON          an | aus; aus = Ansagen nur zaehlen, nichts am TV abspielen (an)
    VORLESER_PORT         Port der Web-Oberflaeche (8770)
    VORLESER_PROFILE      Ordner der Spielprofile (<repo>/profile)
    VORLESER_GALERIE      Ordner der Galerien je Spiel, testdaten/<profil>/ (<repo>/testdaten)
    VORLESER_STIMMEN      Ordner der Stimmvorlagen, je Datei <name>.wav eine Stimme (<repo>/stimmen)
    VORLESER_STANDARDSTIMME  Stimme, wenn das Profil keine festlegt (mann)
    VORLESER_TAKT         Sekunden je Screenshot (1.0)
    VORLESER_EINGANG      Vorlesen nur, wenn die Vordergrund-App so beginnt; leer = immer
                          (com.webos.app.hdmi)
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

import uvicorn

from .galerie import Galerie
from .profil import Profilablage
from .tv import TvKanal
from .web import Dienst, erzeuge_app

REPO = Path(__file__).resolve().parent.parent


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    stimmen = Path(os.environ.get("VORLESER_STIMMEN", REPO / "stimmen"))
    standardstimme = os.environ.get("VORLESER_STANDARDSTIMME", "mann")

    def ocr_fabrik():
        from .ocr import Texterkennung
        return Texterkennung()

    def stimme_fabrik():
        from .stimme import PocketStimme
        return PocketStimme(stimmen, standardstimme)

    tv = TvKanal(os.environ.get("VORLESER_TV", "root@192.168.178.59"),
                 stumm=os.environ.get("VORLESER_TON", "an").lower() in ("aus", "0", "nein"))
    dienst = Dienst(tv, Profilablage(Path(os.environ.get("VORLESER_PROFILE", REPO / "profile"))),
                    ocr_fabrik, stimme_fabrik, takt=float(os.environ.get("VORLESER_TAKT", "1.0")),
                    eingang_praefix=os.environ.get("VORLESER_EINGANG", "com.webos.app.hdmi"),
                    galerie=Galerie(Path(os.environ.get("VORLESER_GALERIE", REPO / "testdaten"))))
    dienst.lade_modelle()
    try:
        uvicorn.run(erzeuge_app(dienst), host="0.0.0.0", port=int(os.environ.get("VORLESER_PORT", "8770")),
                    log_level="warning")
    finally:
        dienst.vorleser.aus()
        tv.schliessen()


if __name__ == "__main__":
    main()
