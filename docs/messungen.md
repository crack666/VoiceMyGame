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

Ab dem Moment, in dem der Text vollständig dasteht. (Bis zum Mitschnitt unten stand hier
„in dem das Dreieck ‚Text fertig' erscheint". Das Dreieck heißt aber „weitere Seite
folgt" und fehlt auf der letzten Seite.)

| Glied | Zeit | Quelle |
|---|---|---|
| Screenshot 1080p | 0,53 s | gemessen, oben |
| OCR | 0,45 s | gemessen, oben |
| erster Ton, CPU-Stimme (Pocket-TTS) | 0,06 s | Jarvis `docs/TTS_VOICE_CLONING.md`, 29.10.2026 (#54) |
| Ton per SSH in den TV (`pacat --device=ptts`) | einige 100 ms | **nicht gemessen** |

Zusammen geschätzt **1,2–1,5 s** bis zum ersten Wort. Der Satz selbst dauert
gesprochen rund 5–6 s.

## 13.12.2026, 16:31–16:36 — Mitschnitt Dragon Ball, 300 Bilder im Sekundentakt

`python -I experimente/mitschnitt.py --dauer 300 --takt 1`, danach
`experimente/korpus_sichten.py`. Der Mensch hat dabei mit NPCs gesprochen und ist
herumgeflogen. Bilder lokal in `aufnahmen/20261213-163154/` (nicht im Repo), 17 davon
als Testfälle in `testdaten/`.

### Bild holen im Dauerbetrieb

| | Wert |
|---|---|
| Bilder | 300 von 300, alle `returnValue:true`, Abstand exakt 1,0 s |
| Dauer je Screenshot (1080p) | 498–808 ms, Median 535 ms |
| TV-Last (`/proc/loadavg`, 1 min) | 13,95–15,09. Vor dem Mitschnitt 14,6: **kein messbarer Anstieg** |
| Vordergrund-App bei Switch | `com.webos.app.hdmi4` (Switch an HDMI 4) |

Die Last von ~14 ist der Grundzustand des TVs seit dem Neustart, nicht unsere.

### Was in Dragon Ball an Text erscheint

| Art | Ort | Dauer | Beispiele |
|---|---|---|---|
| **Dialogbox** | fest unten, oranger Rahmen, Name im Reiter | so lange, bis weitergeklickt wird | Oolong, Dr. Briefs |
| **Sprechblase** | **wechselnd**, auch oben rechts; teils zwei gleichzeitig | 1–2 Bilder | „Wo zur Hölle bin ich?!" |
| **Untertitel** | Mitte links, Name darüber, ohne Box | 1–3 Bilder | Son-Gohan: „Nein, das ist nicht der richtige Weg." |
| Spieleranzeige | unten rechts, im unteren Drittel | dauernd beim Erkunden | „St. 14 Son-Gohan 38749 158" |

- **Kein Schreibmaschinen-Effekt.** Die Box blendet als Ganzes ein (ein Bild halbtransparent)
  und wieder aus.
- **Das Dreieck heißt „weitere Seite folgt"**, nicht „fertig". Es fehlt auf der letzten
  Seite (alter Mann, Dr. Briefs).
- **Weitergeklickt wurde nach 1–7 s.** Eine Seite war teils nur ein Bild lang zu sehen;
  vorgelesen dauert sie ~5 s.

### Änderung erkennen: Pixel statt OCR-Text

**Die OCR liest dasselbe stehende Bild jedes Mal etwas anders.** Box „Mann, der den
Kampfsport satt hat" stand 84 Bilder still und ergab 5 verschiedene OCR-Fassungen
(„satt hat", „satthat", „satt-hat", „denKampfsport" …) und zerfiel in 52 Abschnitte. Ein Vergleich der
OCR-Texte meldete also ständig „neue Box".

Mittlere Grauwert-Differenz zum Vorbild (0–255):

| Bereich | Box steht still (Bilder 2–83) | Seitenwechsel, Ein-/Ausblenden |
|---|---|---|
| unteres Drittel ganz (y ≥ 700) | Median 1,73, **max 24,7** | 11,5–67,7 |
| **nur Textbereich der Box** (x 430–1560, y 850–960) | Median 1,17, **max 9,2** | **17,9–63,0** |

Nur der Textbereich trennt sauber; im ganzen Drittel bewegt sich die Szene hinter der Box
mit. Das bestätigt die Vorgabe „Bereiche je Spiel": Schwelle zwischen ~10 und ~17, dann
ein Bild abwarten, bis die Differenz wieder klein ist (Einblenden 0104 → 0105 → 0106:
17,9 / 18,6 / 0,5), dann lesen. Doppelte Ansagen derselben Box verhindert ein unscharfer
Textvergleich, kein exakter.

### OCR auf dem Mitschnitt

- 657 ms je ganzes Bild im Median (CPU, RapidOCR-Standard), höher als die 417–433 ms am
  Einzelbild; crackdesk war nebenher nicht leer.
- **Umlaute in jedem Fall falsch:** gehort, Ostlichen, ausgeloscht, hore(te), Holle,
  kostlich, Einkaufe, fur, hatte (statt hätte), Bevolkerungsschwund.
- **Namenszeile verliert Leerzeichen:** „LebhafterSchwatzer",
  „FraumitAngstvorBevolkerungsschwund". Für das Vorlesen egal, weil der Name nicht
  gelesen wird.
- „lch" statt „Ich" in einzelnen Bildern, in anderen richtig.

## Übernommen aus Nachbarprojekten (nicht hier gemessen)

| Was | Wert | Quelle, Datum |
|---|---|---|
| Fish Speech S2-Pro, warmer Referenz-Cache | 0,45–0,72× Echtzeit | Jarvis `docs/WYOMING.md`, 29.10.2026 |
| Fish Speech VRAM | 20–26 GB | Jarvis `configs/conversation.yaml`, 02.09.2026 |
| Pocket-TTS `german` int8, CPU | erster Ton 0,06 s, Faktor ~0,2, Streaming; Stimmklon „kaum ähnlich" | Jarvis `docs/TTS_VOICE_CLONING.md`, 29.10.2026 |
| TV-Sprachausgang `ptts` | senkt den TV-Ton während der Ansage auf 0 %, danach zurück auf 100 % | `D:\repos\lg-c2-webos\README.md`, 19.09.2026, auch mit Ohren bestätigt |
| TV-CPU | 4× A76 auf 1,4 GHz, 32-bit-Userland, ~10× langsamer als ein PC | `D:\repos\lg-c2-webos\README.md`, 12.09.2026 |
