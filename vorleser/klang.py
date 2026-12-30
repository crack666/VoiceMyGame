"""Tempo und Lautstaerke der Ansage, und der Ton auf einem Geraet mit Browser statt am Fernseher.

Pocket-TTS kennt weder Tempo noch Lautstaerke. Beides rechnet der Dienst auf dem fertigen Ton: Das Tempo
per WSOLA (Stuecke von 43 ms ueberlappend neu gelegt), die Tonhoehe der Figur bleibt dabei gleich."""
from __future__ import annotations

import threading
import time
from collections.abc import Iterable, Iterator

import numpy as np

TEMPO = (0.7, 1.5)          # Grenzen; darunter und darueber klingt es zerhackt
LAUTSTAERKE = (0.3, 2.0)
KNIE = 0.8                  # ab hier wird beim Verstaerken weich begrenzt statt abgeschnitten


class Tempo:
    """Strom hinein, Strom heraus: faktor 1.2 = 20 % schneller."""

    def __init__(self, faktor: float, rate: int):
        self.faktor = faktor
        self.h = max(64, int(rate * 0.0213))  # halbe Fensterlaenge = Schritt der Ausgabe
        self.such = self.h // 2
        self.fenster = 0.5 - 0.5 * np.cos(np.pi * np.arange(2 * self.h) / self.h)
        self.x = np.zeros(0, dtype=np.float32)
        self.ab = 0            # Eingabestelle von x[0]
        self.k = 0             # naechstes Fenster
        self.letzte = 0        # Eingabestelle des vorigen Fensters
        self.schwanz = np.zeros(self.h, dtype=np.float32)
        self.ein = self.aus = 0

    def rein(self, s: np.ndarray) -> np.ndarray:
        self.x = np.concatenate([self.x, s.astype(np.float32)])
        self.ein += len(s)
        return self._rechne(self.ab + len(self.x))

    def ende(self) -> np.ndarray:
        self.x = np.concatenate([self.x, np.zeros(4 * self.h, dtype=np.float32)])
        rest = self._rechne(self.ab + len(self.x))
        soll = round(self.ein / self.faktor) - (self.aus - len(rest))
        return rest[:max(0, soll)]

    def _rechne(self, verfuegbar: int) -> np.ndarray:
        h, raus = self.h, []
        while True:
            soll = round(self.k * h * self.faktor)
            if max(soll + self.such, self.letzte + h) + 2 * h > verfuegbar:
                break
            if self.k == 0:
                stelle = 0
                stueck = self.x[:2 * h] * self.fenster
                stueck[:h] = self.x[:h]  # der Anfang hat keinen Vorgaenger zum Ueberblenden
            else:
                # Die Stelle suchen, die am besten an das vorige Fenster anschliesst
                von = max(self.ab, soll - self.such)
                weiter = self.x[self.letzte + h - self.ab:][:h]
                feld = self.x[von - self.ab:soll + self.such + h - self.ab]
                aehnlich = np.correlate(feld, weiter, "valid")
                energie = np.cumsum(np.concatenate([[0.0], feld.astype(np.float64) ** 2]))
                norm = np.sqrt(energie[h:] - energie[:-h] + 1e-6)
                stelle = von + int(np.argmax(aehnlich / norm))
                stueck = self.x[stelle - self.ab:][:2 * h] * self.fenster
            raus.append(self.schwanz + stueck[:h])
            self.schwanz = stueck[h:].astype(np.float32)
            self.letzte = stelle
            self.k += 1
            weg = min(self.letzte, round(self.k * h * self.faktor) - self.such) - self.ab
            if weg > 0:
                self.x, self.ab = self.x[weg:], self.ab + weg
        ton = np.concatenate(raus) if raus else np.zeros(0, dtype=np.float32)
        self.aus += len(ton)
        return ton


def lauter(x: np.ndarray, faktor: float) -> np.ndarray:
    """x in -1..1. Ueber KNIE weich begrenzt, damit „lauter“ nicht kratzt."""
    y = x * faktor
    if faktor > 1:
        betrag = np.abs(y)
        y = np.where(betrag > KNIE, np.sign(y) * (KNIE + (1 - KNIE) * np.tanh((betrag - KNIE) / (1 - KNIE))), y)
    return y


def aufbereiten(stuecke: Iterable[bytes], rate: int, tempo: float = 1.0,
                lautstaerke: float = 1.0) -> Iterator[bytes]:
    """PCM s16le mono mit Tempo und Lautstaerke. Bei 1.0 und 1.0 unveraendert durchgereicht."""
    try:
        if tempo == 1.0 and lautstaerke == 1.0:
            yield from stuecke
            return
        strecker = Tempo(tempo, rate) if tempo != 1.0 else None

        def fertig(x):
            return (np.clip(lauter(x, lautstaerke), -1, 1) * 32767).astype("<i2").tobytes()

        for s in stuecke:
            x = np.frombuffer(s, dtype="<i2").astype(np.float32) / 32768
            if strecker is not None:
                x = strecker.rein(x)
            if len(x):
                yield fertig(x)
        if strecker is not None:
            x = strecker.ende()
            if len(x):
                yield fertig(x)
    finally:
        if hasattr(stuecke, "close"):
            stuecke.close()  # haelt die Stimme an, wenn die Ansage abbrach


def pause_davor(ton: bytes, stelle: int, rate: int, zurueck_s: float = 1.5) -> int:
    """Zum Weiterlesen nach einer Pause: die leiseste Stelle kurz vor stelle (in Bytes), also meist
    zwischen zwei Woertern, statt mitten im Wort."""
    schritt = int(rate * 0.02)
    ende = max(0, stelle // 2 - int(rate * 0.1))
    anfang = max(0, ende - int(rate * zurueck_s))
    x = np.frombuffer(ton[anfang * 2:ende * 2], dtype="<i2").astype(np.float32)
    n = len(x) // schritt
    if anfang == 0 or n < 2:
        return 0 if anfang == 0 else anfang * 2
    laut = (x[:n * schritt].reshape(n, schritt) ** 2).mean(axis=1)
    return (anfang + int(np.argmin(laut)) * schritt) * 2


class GeraetAusgabe:
    """Ansagen fuer ein Handy, Tablet oder einen PC mit Kopfhoerer: Die Web-Seite dort holt sie als WAV.
    Gleiche Aufrufe wie TvKanal; am Fernseher bleibt es still."""

    PUFFER_S = 0.6  # Holen und Anlaufen im Browser, so lange laeuft die Ansage dort noch nach

    def __init__(self):
        self._neu = threading.Condition()
        self.nr = 0
        self._ton: list[bytes] = []
        self._rate = 24000
        self._offen = self._gilt = False
        self._beginn = 0.0
        self._zuletzt_geholt = float("-inf")

    @property
    def ansage_laeuft(self) -> bool:
        if not self._gilt:
            return False
        dauer = sum(map(len, self._ton)) / 2 / self._rate
        return self._offen or time.monotonic() < self._beginn + dauer + self.PUFFER_S

    @property
    def gespielt_s(self) -> float:
        """Seit wann das Geraet den Ton abspielt; 0, solange die Ansage noch erzeugt wird."""
        return time.monotonic() - self._beginn if self._gilt and not self._offen else 0.0

    @property
    def hoert_jemand(self) -> bool:
        return time.monotonic() - self._zuletzt_geholt < 15

    def ansage_start(self, rate: int, latenz_ms: int = 200):
        with self._neu:
            self.nr += 1
            self._ton, self._rate, self._offen, self._gilt = [], rate, True, True
            self._beginn = time.monotonic()
            self._neu.notify_all()

    def ansage_daten(self, pcm: bytes):
        self._ton.append(pcm)

    def ansage_ende(self):
        with self._neu:
            self._offen = False
            self._beginn = time.monotonic()
            self._neu.notify_all()

    def ansage_abbruch(self):
        with self._neu:
            self._gilt = self._offen = False
            self._neu.notify_all()

    def stand(self) -> dict:
        return {"nr": self.nr, "gilt": self._gilt}

    def warte(self, nr: int, gilt: bool, sekunden: float = 5.0) -> dict:
        """Kommt zurueck, sobald sich gegenueber (nr, gilt) etwas aendert, sonst nach sekunden.
        Kurz, weil das Beenden des Dienstes darauf wartet (stop_grace_period in docker-compose.yml)."""
        self._zuletzt_geholt = time.monotonic()
        with self._neu:
            self._neu.wait_for(lambda: (self.nr, self._gilt) != (nr, gilt), sekunden)
            self._zuletzt_geholt = time.monotonic()
            return self.stand()

    def ton(self, nr: int, sekunden: float = 20.0) -> tuple[bytes, int] | None:
        """Der ganze Ton der Ansage nr, sobald er fertig ist. None: abgebrochen oder ueberholt."""
        with self._neu:
            self._neu.wait_for(lambda: self.nr != nr or not self._offen, sekunden)
            if self.nr != nr or not self._gilt or self._offen:
                return None
            return b"".join(self._ton), self._rate
