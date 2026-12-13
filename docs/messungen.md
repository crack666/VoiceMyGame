# Messungen

Jeder Abschnitt trägt sein Datum. Zahlen ohne Datum gibt es hier nicht.

## 13.12.2026 — Bild vom TV, OCR auf dem Oolong-Beispiel

### Bild holen (LG C2, als root per SSH)

```bash
luna-send -n 1 luna://com.webos.service.capture/executeOneShot \
  '{"path":"/tmp/cap.jpg","method":"DISPLAY","format":"JPEG","width":1920,"height":1080}'
```

| Auflösung | Dauer je Bild (luna-send bis Antwort) | Größe |
|---|---|---|
| 960×540 | 335–376 ms (3 Läufe) | 70–81 kB |
| 1920×1080 | 521–532 ms (2 Läufe) | 192–250 kB |

`DISPLAY` liefert Video und UI-Ebene zusammen, auch vom HDMI-Eingang (Switch). Echter
Inhalt, kein Schwarzbild. Herleitung, Fallen und Bibliotheken für einen stehenden
Videostrom (`libvtcapture`, `libdile_vt`): `D:\repos\lg-c2-webos\README.md`, Abschnitt
„Bild".

**Falle:** `luna-send` braucht ein offenes stdin, auch mit `-n 1`. Über `ssh -T` aus
einem Skript kommt rc 0 ohne Antwort und ohne Datei; mit `ssh -tt` geht es.

### Text lesen (RapidOCR-Standardmodelle, CPU auf crackdesk)

`python -I experimente/ocr_varianten.py testdaten/dragonball/oolong_wind.jpg`, je
Variante 3 Läufe nach einem Aufwärmlauf:

| Variante | Dauer | Ergebnis |
|---|---|---|
| 1920×1080 ganz | 417–433 ms, Ausreißer bis 1,36 s | **wörtlich richtig**, Konfidenz 0,97–0,99 |
| 960×540 ganz | 245–284 ms | Buchstaben richtig, **Leerzeichen fehlen** („hatmichumgehauen", „warichhier") |
| 960×540 unteres Drittel | 520–1500 ms | wie 960×540, nicht schneller |
| 1920×1080 unteres Drittel | 524–583 ms | richtig, nicht schneller als das ganze Bild |

Folgerung: **in 1080p aufnehmen**. Ein Ausschnitt spart bei RapidOCR keine Zeit, weil
die Erkennung intern auf eine feste Größe skaliert.

Auf `kampf_anzeige.jpg` (Kampf, kein Dialog) liest dieselbe OCR 13 Zeilen in 459 ms,
darunter **„Gegenstande", „Unterstutzung", „BETAUBEN"**: die Standardmodelle
verlieren die Umlaute.

Im Dialog bestätigt (`umlaute_kampfkuenstler.jpg`, 16:26, 1080p, 481 ms):

| erwartet | gelesen |
|---|---|
| Kampfkünstler | Kampfkunstler |
| Ich höre | lch hore |
| über | uber |
| satt hat (Sprecherzeile) | satt-hat |

Jedes Umlautwort ist falsch, dazu die Verwechslung I/l am Satzanfang. Für deutsche
Dialoge braucht es ein anderes Erkennungsmodell, ein Bildmodell oder eine
Wörterbuch-Korrektur danach (offen, Issue A-3).

### Geschätzte Kette für den Oolong-Satz

Ab dem Moment, in dem das Dreieck „Text fertig" erscheint:

| Glied | Zeit | Quelle |
|---|---|---|
| Screenshot 1080p | 0,53 s | gemessen, oben |
| OCR | 0,45 s | gemessen, oben |
| erster Ton, CPU-Stimme (Pocket-TTS) | 0,06 s | Jarvis `docs/TTS_VOICE_CLONING.md`, 29.10.2026 (#54) |
| Ton per SSH in den TV (`pacat --device=ptts`) | einige 100 ms | **nicht gemessen** |

Zusammen geschätzt **1,2–1,5 s** bis zum ersten Wort. Der Satz selbst dauert
gesprochen rund 5–6 s.

## Übernommen aus Nachbarprojekten (nicht hier gemessen)

| Was | Wert | Quelle, Datum |
|---|---|---|
| Fish Speech S2-Pro, warmer Referenz-Cache | 0,45–0,72× Echtzeit | Jarvis `docs/WYOMING.md`, 29.10.2026 |
| Fish Speech VRAM | 20–26 GB | Jarvis `configs/conversation.yaml`, 02.09.2026 |
| Pocket-TTS `german` int8, CPU | erster Ton 0,06 s, Faktor ~0,2, Streaming; Stimmklon „kaum ähnlich" | Jarvis `docs/TTS_VOICE_CLONING.md`, 29.10.2026 |
| TV-Sprachausgang `ptts` | senkt den TV-Ton während der Ansage auf 0 %, danach zurück auf 100 % | `D:\repos\lg-c2-webos\README.md`, 19.09.2026, auch mit Ohren bestätigt |
| TV-CPU | 4× A76 auf 1,4 GHz, 32-bit-Userland, ~10× langsamer als ein PC | `D:\repos\lg-c2-webos\README.md`, 12.09.2026 |
