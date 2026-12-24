"""Die App wie ein Spieler benutzen, ohne Fernseher, Spiel, Modelle und Ton (Durchspielen vom 24.12.2026).

    .venv\\Scripts\\python.exe experimente/spielprobe.py --port 8779 --ordner <leerer Arbeitsordner>

Startet die echte Web-Oberflaeche mit Attrappen: gezeichnete Dialogbilder eines erfundenen Spiels, eine
Texterkennung, die nur Woerter liest, die ganz im Textbereich liegen, und eine Stimme aus einem Piepton.
Nichts verbindet sich mit dem Fernseher, nichts ist zu hoeren. Hoert nur auf 127.0.0.1.

    POST /probe/szene {"name": "wald"}      welches Bild der Fernseher zeigt (Liste: GET /probe/stand)
    POST /probe/kanal {"weg": true}         Verbindung zum Fernseher weg / wieder da
    GET  /probe/stand                       Ansagen, die beim Fernseher ankamen
"""
import argparse
import io
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8779)
ap.add_argument("--ordner", type=Path, required=True)
ap.add_argument("--code", type=Path, default=REPO, help="Repo-Stand, dessen vorleser/ laeuft (Vorher/Nachher)")
args = ap.parse_args()
sys.path.insert(0, str(args.code))

import numpy as np  # noqa: E402
import uvicorn  # noqa: E402
from fastapi import Body  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from vorleser.galerie import Galerie  # noqa: E402
from vorleser.profil import Profilablage  # noqa: E402
from vorleser.protokoll import Protokoll  # noqa: E402
from vorleser.stimmablage import Stimmablage  # noqa: E402
from vorleser.tv import TvAttrappe, TvFehler  # noqa: E402
from vorleser.web import Dienst, erzeuge_app  # noqa: E402

RAHMEN = (214, 170, 60)
LANG = ("Der alte Leuchtturm ist seit vielen Wintern dunkel, und niemand im Dorf traut sich mehr hinauf. "
        "Nimm die Laterne mit und pass gut auf die dritte Stufe auf!")
SZENEN = {
    "wiese": {},
    "menue": {"menue": True},
    "wald": {"name": "Fenja", "text": "Hallo du! Hast du meinen kleinen Igel gesehen?"},
    "turm": {"name": "Käpt'n Brumm", "text": LANG},
    "antwort": {"name": "Fenja", "text": "Danke! Dann suchen wir ihn zusammen."},
    "tippt1": {"name": "Fenja", "text": "Schau mal, dort"},
    "tippt2": {"name": "Fenja", "text": "Schau mal, dort hinten am Bach sitzt"},
    "tippt3": {"name": "Fenja", "text": "Schau mal, dort hinten am Bach sitzt er ja!"},
    "nacht": {"name": "Fenja", "text": "Es ist schon spät.", "rahmen": (110, 90, 40)},
}


def schrift(groesse):
    try:
        return ImageFont.truetype("arial.ttf", groesse)
    except OSError:
        return ImageFont.load_default(groesse)


def zeichne(name=None, text=None, menue=False, rahmen=RAHMEN):
    """Liefert (JPEG, [(x0, y0, x1, y1, Wort)])."""
    b = Image.new("RGB", (1920, 1080), (96, 152, 92))
    d = ImageDraw.Draw(b)
    d.rectangle([0, 0, 1920, 520], fill=(140, 190, 225))
    for x in range(60, 1920, 260):
        d.polygon([(x, 620), (x + 90, 330), (x + 180, 620)], fill=(52, 104, 62))
    worte = []

    def schreibe(x, y, satz, f, breite):
        x0 = x
        for w in satz.split():
            l = d.textlength(w + " ", font=f)
            if x + l > x0 + breite:
                x, y = x0, y + 58
            d.text((x, y), w, font=f, fill=(250, 250, 245))
            worte.append((x, y + 6, x + d.textlength(w, font=f), y + 44, w))
            x += l

    if menue:
        d.rectangle([260, 160, 1660, 900], fill=(38, 40, 66), outline=(120, 124, 170), width=6)
        for i, z in enumerate(("Tasche", "Karte", "Speichern", "Zurück")):
            schreibe(340, 230 + i * 130, z, schrift(46), 900)
    if text:
        d.rectangle([330, 770, 1590, 1010], fill=(38, 40, 66), outline=rahmen, width=8)
        schreibe(390, 800, name, schrift(36), 900)
        schreibe(390, 860, text, schrift(40), 1140)
    puffer = io.BytesIO()
    b.save(puffer, "JPEG", quality=92)
    return puffer.getvalue(), worte


BILDER = {k: zeichne(**v) for k, v in SZENEN.items()}


class Fernseher(TvAttrappe):
    """Zeigt die gewaehlte Szene und spielt Ansagen in Echtzeit ab, ohne Ton."""

    def __init__(self):
        super().__init__([])
        self.szene, self.weg, self.stumm = "wiese", False, False
        self._ende, self._offen = 0.0, False

    ansage_laeuft = property(lambda s: s._offen or time.monotonic() < s._ende, lambda s, v: None)
    verbunden = property(lambda s: not s.weg, lambda s, v: None)

    def _da(self):
        if self.weg:
            self.letzter_fehler = "aus oder im Standby (Connection timed out)"
            raise TvFehler(self.letzter_fehler)
        self.letzter_fehler = None

    def screenshot(self, timeout=6.0):
        self._da()
        return BILDER[self.szene][0]

    def vordergrund(self, timeout=6.0):
        self._da()
        return self.app

    def ansage_start(self, rate, latenz_ms=200):
        self._da()
        self._offen, self._ende = True, time.monotonic()
        self.ansagen.append({"um": round(time.monotonic(), 2), "rate": rate, "bytes": 0, "spitze": 0, "abgebrochen": False})

    def ansage_daten(self, pcm):
        a = self.ansagen[-1]
        a["bytes"] += len(pcm)
        a["spitze"] = max(a["spitze"], int(np.abs(np.frombuffer(pcm, "<i2").astype(int)).max(initial=0)))
        self._ende += len(pcm) / 2 / a["rate"]

    def ansage_ende(self):
        self._offen = False

    def ansage_abbruch(self):
        if self.ansage_laeuft:
            self.ansagen[-1]["abgebrochen"] = True
        self._offen, self._ende = False, 0.0


class Texterkennung:
    """Liest nur Woerter, die ganz im Ausschnitt liegen. Der Ausschnitt ist eine Sicht auf das ganze
    Bild, seine Lage steht also in der Speicheradresse."""

    def __init__(self, tv):
        self.tv = tv
        self.hashes = {}

    def lies(self, rgb):
        if rgb.size == 0:
            return ""
        ganz = rgb
        while isinstance(ganz.base, np.ndarray) and ganz.base.ndim == 3:
            ganz = ganz.base
        versatz = rgb.__array_interface__["data"][0] - ganz.__array_interface__["data"][0]
        y0, x0 = versatz // ganz.strides[0], versatz % ganz.strides[0] // 3
        y1, x1 = y0 + rgb.shape[0], x0 + rgb.shape[1]
        schluessel = hash(ganz[::16, ::16].tobytes())
        if schluessel not in self.hashes:
            for name, (jpeg, worte) in BILDER.items():
                self.hashes[hash(np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB"))[::16, ::16].tobytes())] = worte
        return " ".join(w for a, b, c, d, w in self.hashes.get(schluessel, [])
                        if a >= x0 and b >= y0 and c <= x1 and d <= y1)


class Piepstimme:
    rate, standard = 24000, "mann"

    def __init__(self):
        self.namen = ["alt", "frau", "kind", "mann"]

    def sprich(self, text, stimme=None):
        hoehe = {"alt": 90, "mann": 120, "frau": 210, "kind": 300}.get(stimme or "mann", 160)
        n = int(self.rate * 0.065 * len(text))
        t = np.arange(n) / self.rate
        ton = (np.sin(2 * np.pi * hoehe * t) * 9000).astype("<i2")
        for i in range(0, n, 4800):
            time.sleep(0.02)
            yield ton[i:i + 4800].tobytes()


tv = Fernseher()
o = args.ordner
for teil in ("profile", "galerie", "eigene"):
    (o / teil).mkdir(parents=True, exist_ok=True)
dienst = Dienst(tv, Profilablage(o / "profile"), lambda: Texterkennung(tv), Piepstimme, takt=0.5,
                galerie=Galerie(o / "galerie"), stimmablage=Stimmablage(args.code / "stimmen", o / "eigene"),
                protokoll=Protokoll(o / "protokoll"))
dienst.lade_modelle(warten=True)
app = erzeuge_app(dienst)


@app.post("/probe/szene")
def szene(daten: dict = Body(...)):
    tv.szene = daten["name"] if daten["name"] in BILDER else tv.szene
    return {"szene": tv.szene}


@app.post("/probe/kanal")
def kanal(daten: dict = Body(...)):
    tv.weg = bool(daten["weg"])
    tv.weg_seit, tv.weg_grund = (time.monotonic(), "antwortete nicht mehr (Netz oder WLAN)") if tv.weg else (None, None)
    if hasattr(tv, "melder") and tv.melder:
        tv.melder("tv_weg" if tv.weg else "tv_da", **({"grund": tv.weg_grund} if tv.weg else {"nach_s": 7}))
    return {"weg": tv.weg}


@app.get("/probe/stand")
def stand():
    return {"szene": tv.szene, "szenen": list(BILDER), "ansagen": tv.ansagen,
            "jetzt": round(time.monotonic(), 2)}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
