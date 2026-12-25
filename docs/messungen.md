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
*Nachtrag 13.12.2026, 18:38:* Das gilt nur für die Standard-Skalierung. Mit
`Det.limit_type: max` liest der Ausschnitt in 0,15 s (Abschnitt „Texterkennung:
Kandidaten").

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
| erster Ton, CPU-Stimme (Pocket-TTS `german` int8) | 0,05 s | gemessen 13.12.2026 18:02, unten (bis dahin: 0,06 s aus Jarvis #54) |
| Ton per SSH in den TV (`pacat --device=ptts`), ab erstem Audiostück | 0,04–0,11 s | gemessen 13.12.2026 18:23, unten (bis dahin: „einige 100 ms, nicht gemessen") |
| Stille am Anfang der Pocket-Ausgabe | 0,27–0,47 s | gemessen 13.12.2026, unten; ließe sich abschneiden |

Zusammen **1,1–1,2 s** bis zum Ton am TV, mit der Stille vorn 1,4–1,6 s bis zum ersten
Wort. Dazu kommt das Warten auf den nächsten Screenshot im Sekundentakt, im Mittel 0,5 s.
(Bis zur TV-Messung stand hier „geschätzt 1,2–1,5 s bis zum ersten Wort".) Der Satz
selbst dauert gesprochen rund 5–6 s.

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

## 13.12.2026, 18:01 — Stimmen im Vergleich (Issue #4, crackdesk-Seite)

`experimente/stimmen_vergleich.py` spricht dieselben vier Dialogtexte aus
`testdaten/faelle.yaml` (Oolong, Kampfkünstler, alter Mann, Dr. Briefs; mit Umlauten) mit
jeder Stimme. Gemessen wird vom fertigen Text bis zum ersten Audiostück bzw. bis zum fertigen
Satz, nach einem Aufwärmsatz.

Umgebung:
- crackdesk, Ryzen 9 7950X3D, WSL2
- venv `~/.venvs/spiel-vorleser-tts`, torch 2.15.0+cpu
- GPU-Stimmen über HTTP: OmniVoice ist der Jarvis-Dienst `:8181`, Fish S2-Pro der
  ai-stack-Container `:8180`. Fish wurde dafür gestartet und danach wieder gestoppt.

Pocket, OmniVoice und Fish klonen. Als Vorlage dient ein mit Piper gerenderter
Thorsten-Satz (CC0), damit alle nach demselben Sprecher klingen.

| Stimme | läuft auf | erster Ton | ganzer Satz (5–7 s Audio) | Faktor |
|---|---|---|---|---|
| Piper `de_DE-thorsten-high` | CPU | 0,17–0,49 s | 0,43–0,62 s | 0,07–0,09 |
| Kokoro-Deutsch (Thorsten-Voice/Kokoro, Epoche 5) | CPU | 0,55–0,81 s | 0,55–0,81 s | 0,11–0,13 |
| Pocket-TTS `german` int8 | CPU | **0,05–0,06 s** | 0,79–1,11 s | 0,17–0,18 |
| Pocket-TTS `german_24l` | CPU | 0,34–0,40 s | 4,9–6,6 s | **0,95–0,99** |
| OmniVoice | GPU | 0,90–1,12 s | wie erster Ton | 0,16–0,24 |
| Fish S2-Pro | GPU | 2,2–3,0 s | wie erster Ton | 0,43–0,44 |

Was die Zahlen heißen:
- **Piper und Kokoro** liefern satzweise: Das erste Stück ist der erste Satz.
  „Erster Ton" ist deshalb so lang wie der Satz.
- **Pocket streamt wirklich.** Die große Variante `german_24l` ist aber auf der CPU knapp
  so langsam wie Echtzeit und würde bei Last stocken.
- **OmniVoice und Fish** antworten erst mit dem fertigen Satz.

**Verständlichkeit, maschinell.** `experimente/stimmen_pruefen.py` lässt Whisper
large-v3-turbo jede Hörprobe zurücklesen:
- Wortfehlerrate 0,013–0,026 bei allen sechs, das sind 1–2 von 77 Wörtern. Es ist
  meist „Haha" als „ha".
- Alle sieben Umlautwörter kommen bei allen Stimmen an (Kampfkünstler, höre, über, gehört,
  Östlichen, ausgelöscht, hätte).

Das Ohr entscheidet der Mensch. Die Hörproben liegen in `ausgabe/stimmen/` (gitignored).

Die TV-Seite steht im nächsten Abschnitt.

## 13.12.2026, 18:23 — Tonweg in den TV (Issue #4, nach Bescheid im Chat)

`experimente/tonweg_messen.py` spricht mit Pocket-TTS klein über den Sprachausgang `ptts`.

Bedingungen:
- Zehn Ansagen, der TV zeigte den Bildschirmschoner, kein Spielton.
- Format: 24 kHz mono s16le; PulseAudio auf dem TV wandelt selbst auf 44,1 kHz stereo.
- `pacat --latency-msec=200`.

Zwei Wege wurden verglichen:
- **ssh:** je Ansage ein neuer SSH-Aufruf mit `pacat`.
- **Kanal:** ein stehender SSH-Kanal zu `experimente/tv_ton.py`, das je Ansage `pacat`
  auf dem TV startet.

Die Uhren von TV und crackdesk sind über den Kanal abgeglichen: Rundlaufzeit 0,7–0,9 ms,
Drift 8 ms über den ganzen Lauf.

**Womit gemessen wurde.** Mit dem TV-Mikrofon ging es nicht:
- `hw:1,0` hält LGs `voiceinput_sound` („Device or resource busy").
- Dessen bereinigter Strom (Jarvis' Satellit) rechnet den TV-Ton heraus.

„Ton am TV" ist deshalb der Zeitpunkt, an dem PulseAudio die Wiedergabe startet
(`pacat -v`: „Stream started."). Dazu kommt die Latenz des Sinks `ptts`, die der TV
während der Ansage meldet. Was danach noch bis zum Lautsprecher dazukommt (DSP, Verstärker),
ist nicht gemessen.

Dass wirklich gespielt wurde, zeigt die Wiedergabedauer: `pacat` lief jeweils so lange wie
das Audio plus 0,1–0,15 s. Mitten im Satz gab es keinen Unterlauf, nur den üblichen am Ende
nach „Got EOF".

| Weg | Pause davor | erstes Audiostück | Wiedergabe startet | Sink-Latenz | **Ton am TV** |
|---|---|---|---|---|---|
| ssh | 7 s (kalt) | 0,053–0,056 s | 0,115–0,120 s | 38 ms | **0,15–0,16 s** |
| ssh | 1,5 s (warm) | 0,048–0,050 s | 0,088–0,095 s | 39–41 ms | **0,13–0,14 s** |
| Kanal | 7 s (kalt) | 0,053–0,061 s | 0,065–0,077 s | 27–29 ms | **0,09–0,11 s** |
| Kanal | 1,5 s (warm) | 0,059–0,068 s | 0,074–0,082 s | 40–42 ms | **0,12 s** |

Alle Zeiten zählen ab dem fertigen Text.

Was die Zahlen zeigen:
- **Der Weg macht kaum einen Unterschied.** Der stehende Kanal spart 20–40 ms gegenüber
  dem SSH-Aufbau je Ansage.
- **Kalt kostet nichts.** `pacat` meldete auch nach 7 s Pause „suspended: no" beim
  Verbinden.
- **Die Stille am Anfang ist der größere Posten.** Pocket beginnt jeden Satz mit
  0,27–0,47 s Ausgabe unter 2 % Pegel. Das erste Wort kommt also erst nach 0,4–0,6 s, wenn
  man sie nicht abschneidet.

**Abbruch** (im Kanal, zweimal nach 2 s Ansage):
- `pacat` war binnen der Uhrgenauigkeit (±8 ms) sofort beendet.
- Hörbar still sollte es danach mit der Sink-Latenz sein, also nach 30–40 ms.
- Zusammen **etwa 0,05 s**.
- Über SSH je Ansage gibt es diesen Befehlsweg nicht. Dort müsste man den Prozess auf
  dem TV gezielt beenden.

**Fish S2-Pro** ist am TV nicht gemessen, sondern gerechnet:
- Fish liefert erst den fertigen Satz, nach 2,2–3,0 s (Messung 18:01 oben).
- Mit dem Tonweg von 0,04–0,11 s ergibt das **2,2–3,1 s** bis zum Ton am TV.
- Nicht gemessen, weil der Mensch Pocket gewählt hat und Fish damit wegfällt.

## 13.12.2026, 18:31 — Spielprofil Dragon Ball gegen die Testfälle (Issue #7)

Werkzeug: `experimente/profil_pruefen.py` mit `profile/dragonball.yaml`. Gerechnet auf
crackdesk-CPU mit RapidOCR-Standardmodellen (venv `D:\repos\LAN\film\.venv`). Je Testbild
prüft das Skript zuerst die Merkmale. Nur wenn sie passen, liest es den Textbereich.

**Vermessung.**
- Die Textzeilen aller neun Dialogboxen liegen bei x 427–1488, y 840–956. Daraus wird der
  Textbereich `[410, 830, 1090, 135]`.
- Der Namensreiter liegt darüber bei y 757–810, außerhalb.
- Die orange Rahmenlinie steht bei allen Boxen fest: oben y 802–809, unten y 984–989.
  Das gilt auch für die dreizeilige Box.

| | Dialogboxen (9) | alle anderen (11) |
|---|---|---|
| Anteil Orange in den Merkmalstreifen (Toleranz 40) | 0,74–1,00 | 0,00–0,01 |
| als Box erkannt | 9 | 0 |

Die anderen elf Bilder sind Sprechblasen, Untertitel, HUD, die Kampfanzeige und die halb
ein- oder ausgeblendete Box. Mit Toleranz 60 kam ein bräunlicher Boden in `zwei_blasen` auf
0,61. Deshalb steht im Profil Toleranz 40 bei Mindestanteil 0,5.

**Zeit.**
- Die Merkmalprüfung kostet 0,2–0,5 ms je Bild.
- Die Texterkennung auf dem Ausschnitt dauert 0,60–0,99 s, das erste Bild mit Aufwärmen
  1,3 s.
- Auf dem ganzen Bild waren es 0,42–0,66 s (oben, 13.12. vormittags). Der Ausschnitt ist also
  langsamer, nicht schneller. RapidOCR vergrößert jedes Bild auf mindestens 736 px kurze
  Seite, aus 135 px Höhe wird dann ein sehr breites Bild. Am 13.12.2026, 18:38 bestätigt
  (#3, Abschnitt „Texterkennung: Kandidaten"). Bis dahin stand hier „Vermutlich …
  Nicht geprüft".

**Text.**
- Ohne Namen in allen neun Fällen.
- Wortfehlerrate 0–0,27 wörtlich. Mit gefalteten Umlauten (ä→a usw.) bleibt 0–0,09.
- Was übrig bleibt, ist „lch“ statt „Ich“ zweimal und ein überzähliges „s“ in
  `alter_mann_seite1`.
- Die Fehler liegen also an der Texterkennung (#3), nicht am Profil.
- Fehlende Leerzeichen nach Kommas („kam,war“) stören das Vorlesen nicht.

**Nicht mehr nötig: auf ein zweites, stillstehendes Bild warten.** Die halb eingeblendete
Box (`box_blendet_ein`) besteht das Merkmal nicht (0,01). Damit kann der Vorleser lesen,
sobald das Merkmal passt und sich der Textbereich geändert hat.

## 13.12.2026, 18:38 — Texterkennung: Kandidaten im Textbereich (Issue #3)

Werkzeug: `experimente/ocr_kandidaten.py` (Windows-venv `.venv`, siehe Skriptkopf).
- Gerechnet wurde auf der crackdesk-CPU.
- Gelesen wird nur der Textbereich aus `profile/dragonball.yaml` (1090×135 px) der neun
  Dialogboxen. Die elf anderen Testbilder fallen schon am Merkmal heraus (#7).
- Zusammen haben die neun Texte 157 Wörter, darunter 10 mit Umlaut.
- Zeiten gelten je Box, nach einem Aufwärmlauf.

| Kandidat | Wortfehler | Umlautwörter falsch | Box wortgenau | Zeit Median (max) |
|---|---|---|---|---|
| RapidOCR PP-OCRv4 ch (bisheriges Standardmodell) | 15/157 | 10/10 | 4/9 | 0,47 s (0,67) |
| … plus Wörterbuch-Korrektur | 9/157 | 6/10 | 4/9 | dto. |
| PP-OCRv6 tiny | 2/157 | 0/10 | 8/9 | 0,08 s (0,11) |
| **PP-OCRv6 small** | **0/157** | **0/10** | **9/9** | **0,15 s (0,18)** |
| PP-OCRv6 small, Standard-Skalierung | 2/157 | 0/10 | 8/9 | 0,36 s (0,41) |
| PP-OCRv6 medium | 0/157 | 0/10 | 9/9 | 0,28 s (0,39) |
| PP-OCRv5 latin | 0/157 | 0/10 | 9/9 | 0,17 s (0,21) |
| **Windows.Media.Ocr de-DE** | 2/157 | 0/10 | 8/9 | **0,009 s (0,010)** |

Versionen: RapidOCR 3.10.1 mit onnxruntime 1.32.0; Windows-OCR über `winrt-runtime` 4.2.1.
Die Wörterbuch-Korrektur ersetzt Wörter ohne Umlaut durch eine Umlautvariante, wenn diese
laut `wordfreq` (Deutsch) deutlich häufiger ist, dazu „lch" → „Ich". Bei PP-OCRv6,
PP-OCRv5 und Windows ändert sie nichts.

Befunde:
- **Die Umlaute sind gelöst, sobald das Modell sie kennt.** Das alte PP-OCRv4 ch hat
  keine Umlaute im Zeichensatz. PP-OCRv6 (mehrsprachig, Deutsch laut Modellkarte),
  PP-OCRv5 latin und Windows lesen alle zehn Umlautwörter richtig.
- **Ein Wörterbuch hilft nur halb.** Es rettet 4 von 10 Umlauten. „hatte" für „hätte"
  und „Einkaufe" für „Einkäufe" sind selbst gültige Wörter und bleiben falsch.
- **Nicht hochskalieren.** RapidOCR vergrößert im Standard jedes Bild auf mindestens
  736 px kurze Seite (`Det.limit_type: min`). Mit `limit_type: max` und
  `limit_side_len: 1100` bleibt der Ausschnitt in Originalgröße. Das macht ihn 2,4-mal
  schneller und dabei genauer (0 statt 2 Wortfehler). Das erklärt auch die langsame
  Erkennung auf dem Ausschnitt in #7.
- **Satzzeichen und Leerzeichen**, wichtig für die Betonung beim Vorlesen:
  - PP-OCRv6 small lässt einmal ein Komma weg („manchmal wie") und macht aus „gut ..." ein
    „gut .".
  - Windows trifft alle Satzzeichen, schreibt aber einmal „mirzu" statt „mir zu".
  - Die Wortfehler oben zählen nur Wörter.
- **Die übrigen elf Testbilder** (Sprechblasen, Untertitel, Menüs, Spielszenen) enthalten
  nichts, was vorgelesen werden soll. Sie fallen am Merkmal des Profils heraus (20/20,
  Abschnitt 18:31) und kommen nicht bei der Texterkennung an.
- **Nicht gemessen:**
  - Tesseract: Es ist nicht installiert, und zwei Kandidaten lesen schon fehlerfrei bzw.
    fast fehlerfrei.
  - Ein Bildmodell (Qwen-VL-Klasse, GPU): Für den gewählten Weg A braucht es keins.
  - Die spielunabhängige Regel „neu erschienen und stillstehend = Dialog": Seit dem
    Spielprofil entscheidet das Erkennungsmerkmal (`docs/02-tradeoffs.md` § Gewählt).

**Empfehlung je Szenario:**
- **A (gewählt):**
  - **PP-OCRv6 small über RapidOCR mit `limit_type: max`.** Es liest wortgenau, braucht
    0,15 s und läuft unter Windows, WSL und Docker gleich.
  - **Windows.Media.Ocr** ist die Alternative, falls der Vorleser ohnehin nativ unter
    Windows läuft. Sie ist 15-mal schneller, braucht keine Modelldateien und setzt die
    Satzzeichen besser, schreibt aber gelegentlich Wörter zusammen.
  - Der Unterschied von 0,14 s ist klein gegen 0,53 s für den Screenshot. Welche der
    beiden, hängt davon ab, wo der Dienst läuft (Spec-Lock).
- **B:** Hier war das Bildmodell vor allem wegen der Umlaute im Gespräch. Dieser Grund
  fällt weg, und es wäre langsamer und fiele bei zugem GPU-Tor aus.
- **C:** Die CPU-Erkennung aus A trägt allein. Ein Bildmodell bliebe nur für den
  Profil-Vorschlag (Soll), dort wäre es dann zu messen.

## 13.12.2026, 19:06 — Erste Version am TV (Issue #11)

Container `spiel-vorleser` auf crackdesk (`docker compose up -d` aus WSL), Ton an. Der
Mensch hatte das Einschalten im Chat verlangt, weil gerade Dragon Ball lief.

**Start und Takt:**
- Image 2,3 GB (python:3.12-slim mit torch-CPU).
- Die Texterkennung lädt in 0,4 s, die Stimme in 5,5 s, davon 0,9 s für das Kodieren der
  Stimmvorlage.
- Ein Takt dauert 0,51–0,63 s: Screenshot, Merkmal und gelegentlich die Erkennung.
- Die erste Box nach dem Einschalten war „J-Jawohl, Meister Kaio!“, Erkennung 215 ms.
- Von einem anderen Gerät ist `http://192.168.178.196:8770/` ohne Firewall-Regel
  erreichbar; geprüft mit `curl` von crackdesk selbst über die LAN-Adresse.

**Mitschnitt als Probe:** Die 300 Bilder aus `aufnahmen/20261213-163154` liefen mit der
echten Erkennung Bild für Bild durch die Schleife.
- Die Box erscheint dort 7-mal.
- Es gab 10 Ansagen, je neue Seite oder neues Öffnen eine.
- Die Erkennung lief 15-mal. Die fünf Läufe darüber hinaus kamen vom Hintergrund, der
  durch die halb durchsichtige Box scheint und den Fingerabdruck bewegt. Der Text war
  dabei gleich, also gab es keine Ansage.
- Zweimal wurde dieselbe Box erneut gelesen. Beide Male war sie ein Bild lang zu und dann
  wieder offen: Die Figur wurde erneut angesprochen (Bilder 112/113 und 138–140 gesichtet).
- Der längste Schritt dauerte 364 ms, mit Erkennung.

**Nicht gemessen:** Zeit vom Erscheinen der Box bis zum ersten Wort am TV. Die Kette
rechnet sich auf 1,3–1,4 s (`01-anforderungen.md`). Ob sie hält, zeigt der Spieltest (#12).

## 13.12.2026, 19:47 — Box sitzt je nach Szene ein paar Pixel anders (Issue #14)

Von 19:23 bis 19:47 las der Vorleser nichts mehr, obwohl Dialogboxen kamen (Meldung des
Menschen).
- **Ursache:** Die Box „Yajirobi" sitzt 4–5 px höher als alle bisherigen Fälle. Der
  Rahmen unten lag bei y 980–984, das Merkmal suchte bei y 985–988 und fand 3 % Orange.
- **Gemessen an allen Dialogboxen der Testfälle plus dieser:** Rahmen oben y 797–809,
  unten y 980–989.
- **Neue Streifen** `[1000, 794, 400, 20]` und `[600, 976, 800, 16]`, Mindestanteil 0,2:
  - Boxen liegen damit bei 31–100 %.
  - Alle anderen Testbilder und die Bilder ohne Box aus dem Mitschnitt liegen bei
    höchstens 5 %.
  - Der Mitschnitt erkennt die Box weiter in genau denselben 130 Bildern.
- Nach dem Neuladen des Profils (19:47:12) wurde die stehende Box sofort gelesen.
- Neuer Testfall: `yajirobi_einzeilig.jpg`.

**Lehre für Profile:** Den Merkmalstreifen nicht genau auf die Linie legen, sondern ein paar
Pixel darüber und darunter mitnehmen, und den Mindestanteil entsprechend senken.

## 13.12.2026, 19:52 — Diagnose-Werkzeug am TV (Issue #16)

- **Echter Lauf** über den Dienst: Screenshot 1920×1080 geholt. In dem Moment stand keine Box.
  Beide Merkmale lagen bei 0 %, auch 30 px darüber und darunter fand sich kein Orange.
  Die Texterkennung brauchte 314 ms (Windows-venv, Modell frisch geladen). Exit 1.
- **Fall aus #14 nachgestellt:** Yajirobi-Bild mit dem alten unteren Merkmal
  `[600, 985, 800, 4]`, Mindestanteil 0,5.
  - Das Merkmal fand 3,3 %, die Farbe lag in den Zeilen y 980–984.
  - Vorschlag: `[600, 976, 800, 13]`, Mindestanteil 0,23 (hier 39 %).
  - Mit diesem Vorschlag trennt das Profil weiter alle 21 Testfälle richtig (Test
    `test_vorschlag_haelt_auf_allen_testbildern`).

## 13.12.2026, bis 20:04 — Name lesen und Grundstimmen (Issue #18)

**Name der Figur** (Feld `sprecher`, PP-OCRv6 small, Windows-venv):
- Auf allen 10 Dialogboxen der Testfälle richtig gelesen, je 30–60 ms. Der erste Aufruf
  dauerte 240 ms, weil das Modell da noch warm lief.
- Einmal kam „alter-Mann“ statt „alter Mann“. Die Zuordnung vergleicht nur Buchstaben und
  Ziffern, daran ändert das nichts.

**Stimmentwurf mit OmniVoice** (`experimente/stimmen_entwerfen.py`):
- Lief im Container `jarvis-omnivoice` (GPU über das Tor), weil das Modell nur dort im
  HF-Cache liegt. Die Jarvis-API bietet kein `instruct`.
- Je drei Versuche, 8,4–8,7 s, mittlere Tonhöhe:

| Stimme | `instruct` | F0 der Versuche |
|---|---|---|
| frau | female, young adult, moderate pitch | 281, 292, 247 Hz |
| kind | male, child, high pitch | 408, 385, 398 Hz |
| alt | male, elderly, low pitch | 154, 164, 158 Hz |
| mann (Thorsten, zum Vergleich) | – | 120 Hz |

**Pocket mit diesen Vorlagen** (`experimente/grundstimmen_pruefen.py`):
- Zwei Spielsätze je Vorlage. 5 s Ton brauchten 1 s Rechnung, also so schnell wie mit
  Thorsten.
- Whisper large-v3-turbo las alle Sätze richtig. Fehler gab es nur beim Namen „Yamchu“
  (Yamshu, Yamchi, Janko).
- Gewählt wurden:
  - `frau` = Versuch 2: 258 Hz nach Pocket. Versuch 0 lag bei 320 Hz und klingt eher nach Mädchen.
  - `kind` = Versuch 0: 369 Hz.
  - `alt` = Versuch 0: 153 Hz.
  - `mann` bleibt Thorsten mit 122 Hz.
- Hörprobe: `ausgabe/stimmen/hoerprobe_grundstimmen.wav` (Mann, Frau, Kind, Alt).

**Im Container** (20:04): Vier Stimmen laden in 6,9 s, mit einer Stimme waren es 5,5 s.

## 13.12.2026, 22:46–23:01 — Zelda TotK: Menü, Kante, getippter Text (Issue #22)

Erstes Profil aus der Web-Oberfläche (22:46), ein Farbmerkmal auf dem Oberrand der Box:
`[539, 801, 823, 13]`, Farbe `[59, 70, 64]`, Mindestanteil 0,48. Im Verlauf bis 22:47 wurden
Inventartexte vorgelesen („12 1“, „9“, Beschreibung von Hyrule-Gras). Eine getippte Box kam
viermal, jedes Mal länger („Aber, aber...“ bis zum ganzen Satz).

**Mitschnitt** `aufnahmen/20261213-225103` (283 Bilder, 1 s Takt, 22:51–22:56): Inventar
0–73, offene Welt und Hinweise 74–91, Dialog mit Nobo 92–282 (heller Modus der Box).

| Merkmal | Inventar | offene Welt | Dialog |
|---|---|---|---|
| Farbmerkmal von 22:46 (Anteil) | 0,51 | 0,56–0,94 | 0,39–0,57 |
| Kante oben `[600,788,720,22]`, unten dunkler, Faktor 0,8 | 0,42 | ≤ 0,28 | 0,86–0,90 |
| Kante unten `[600,976,720,22]`, oben dunkler | 0,51 | ≤ 0,23 | 0,86–0,98 |
| Beige Leiste `[0,1020,800,50]`, Farbe `[216,216,197]` | 0,77 | 0 | 0 |

- Die Box dunkelt den Hintergrund auf 0,60 ab (Median je Spalte). Dunkler Modus (Screenshot
  23:00): 0,29–0,32, Kanten 0,94/0,96.
- Neues Profil (zwei Kanten ab 0,6 plus Ausschluss Leiste ab 0,5): Box in genau den Bildern
  92–282, in keinem anderen.
- **Getippter Text:** Fingerabdruck-Abweichung zum Vorbild während des Tippens 10–24, danach
  0,3–2,5 (Ausreißer 5,6–8,4 in 4 von 190 Bildern). Mit `stabil_bilder: 2` liest der Vorleser
  das zweite Bild mit fertigem Text, also etwa 1 s nach dem letzten Buchstaben.
- OCR liest rote Hervorhebungen im dunklen Modus richtig, den Namen („Nobo“) im Feld
  `sprecher` auch.
- Galerie `testdaten/zelda-totk/`: 12 Bilder aus Mitschnitt und Screenshot, 7 mit Box.

## 13.12.2026, 23:08–23:13 — Zelda: gewählte Antwort (Issue #25)

Screenshot 23:08 bei Terri: Der gewählte Eintrag („Verkaufen!“) hat einen dünnen hellen Rahmen,
Helligkeit 150–185 in den Zeilen 786/787 und 850/851, also 64 px Abstand. Innen daneben 30–36,
die Lücken zwischen den Einträgen (Boden) 90–108. Die anderen Einträge haben keinen hellen Rand.

**Mitschnitt** `aufnahmen/20261213-230958` (114 Bilder, 1 s Takt), der Mensch bewegte den Pfeil:
- Gefunden in jedem Bild mit Liste: 3 Einträge (y 711/789/867) und 4 Einträge (633/711/789/867).
- OCR las jeden gewählten Eintrag richtig. Im Abbrechen-Eintrag kam der B-Knopf als „B“ mit; das
  Textrechteck endet seitdem bei x 1790.
- Keine Liste gefunden in den 283 Bildern von 22:51 und den 300 Dragon-Ball-Bildern.
- Durch die echte Schleife gespielt: zuerst las die Antwort vor der Frage. Die Frage wartete
  auf ihr zweites Bild, die Antwort nicht; danach fehlte die Antwort. Seit die Antwort auf
  offene Boxen wartet: Frage, dann jeder Pfeilstand einmal (10 Ansagen, alle in der richtigen
  Reihenfolge).
- Zwei Boxen, die nur je ein Bild lang standen („So spät am Tag…“, „Willkommen in unserem
  Stall…“), blieben ungelesen. Das ist der Preis von `stabil_bilder: 2`.

## 15.12.2026, 13:10–13:17 — Eigene Stimme über die Web-Oberfläche (Issue #33)

Am Container, TV aus, Vorlesen aus. Als Probe diente ein Satz der Grundstimme `frau`, den die
Seite selbst über `probe.wav` erzeugt hat (7,7 s). Danach lief der Weg wie bei einer echten Datei:
Der Browser dekodiert, schneidet und lädt hoch.

- **Ausschnitt** 0,5–7,0 s: gespeichert als WAV 24 kHz mono 16 bit, 6,5 s, Spitze 0,9, RMS 0,071.
- **Hochladen und Einlesen durch Pocket:** 1,06 s vom Klick bis „bereit“.
- **Probe im Browser:**
  - 1,6 s Ton in 0,35 s.
  - Die erste Probe, 7,7 s Ton mit `frau`, brauchte 3,2 s.
- **Verständlich:** Whisper large-v3-turbo (CPU, int8) las die Probe mit der hochgeladenen Stimme
  wortgenau zurück: „Hallo, ich bin Bulma. Kommst du mit zur Capsule-Korporation? Ich habe dort
  etwas gebaut.“
- **Neustart:** Stimme und Zuordnung (Bulma → `test-probe`) waren danach noch da.
  Löschen nahm beides wieder weg.
- **Nicht geprüft:** das Zählen gehörter Figuren am TV, weil der TV aus war. Ein Test deckt es ab.

## 15.12.2026, 16:00–16:25 — Pokémon Let's Go, Pikachu! (Issue #35)

Mitschnitt `aufnahmen/20261215-1601-pokemon` (nicht versioniert): 600 s im Takt 1,2 s über den
Dienst, 498 verschiedene Bilder, alle von Hand gesichtet. Das Profil des Menschen von 15:52 las
zwischen 15:52 und 16:00 keine einzige Box.

- **Ursache 1, Boxfarbe:** Das Merkmal erwartete (236, 237, 234) mit Toleranz 40 und kam im
  Spiel auf 0 %. Die Box ist halb durchsichtig. Gemessen:
  - (201, 202, 199) auf der Route;
  - (187, 200, 185) über dem dunklen Team-Bildschirm;
  - (195, 210, 194) über dem blauen Pokédex.

  Mitte (212, 220, 212) mit Toleranz 50 trifft alle drei.
- **Ursache 2, Kampfbox:** Kampftext steht in einer eigenen Box, links unten (x 0–1440,
  y 877–1080), mit einer blau-grünen Linie oben, (108, 140, 193) links. Das Profil kannte sie nicht.
- **Ursache 3, getippter Text:** Das Spiel tippt Buchstabe für Buchstabe („Pikachu erhält 44 Erfa“).
  Live las der Vorleser um 16:15 „Pikachu er“. Mit der alten Regel (mittlere Abweichung ≤ 4)
  galten in diesem Mitschnitt 10 Paare mit verschiedenem Text als gleich, im Mittel nur
  1,4–3,6 auseinander:
  - getippter Text gegen den fertigen;
  - zwei Level-Meldungen direkt nacheinander, Mittel 1,8.
- **Neue Regel** (mittlere Abweichung ≤ 4 und weniger als 5 Zellen über 35, `fp_messen.py` im
  Container, Text per Erkennung verglichen):

  | Mitschnitt | Paare gleich / anders | alt: anders als gleich | neu: anders als gleich | gleich als neu (alt = neu) |
  |---|---|---|---|---|
  | Pokémon 20261215-1601 | 65 / 26 | 10 | 0 | 1 |
  | Dragon Ball 20261213-163154 | 120 / 3 | 0 | 0 | 3 |
  | Zelda 20261213-225103 | 186 / 5 | 0 | 0 | 2 |
  | Zelda 20261213-230958 | 202 / 10 | 0 | 0 | 62 |

  Gleicher Text mit Mittel ≤ 4 hatte höchstens 2 Zellen über 35, anderer Text mindestens 10.
  Die 62 bei Zelda sind Bilder, in denen der Hintergrund durch die Box scheint (Mittel über 4).
  Der Textvergleich danach fängt sie ab.
- **Treffer der Merkmale:** Im ganzen Mitschnitt wird jede Box erkannt, und es gibt keinen Fehlgriff.
  - Ausgeschlossen werden:
    - graue Übergänge;
    - das Beutel-Menü;
    - der gelbe Beutel;
    - die Pokémon-Bildschirme;
    - der Pokédex.
  - Meldungen haben rechts einen lila Rand (153, 127, 195, x 1544–1552). Gespräche haben dort
    Weiß (202–212).
  - 34 Bilder liegen als Galerie in `testdaten/pokemongopikachu`.
- **Erkennung (RapidOCR im Container):** 24 Bilder, alle Sätze richtig, 36–347 ms. Beispiele:
  - „Pokémon-Trainer Lukas setzt Evoli ein!“
  - „Soll eine bekannte Attacke durch Doppelkick ersetzt werden?“
  - „Klasse! Nidoran wurde gefangen!“
- **Weiter-Ball, nicht genutzt:** Unter fertigem Gesprächstext wippt rechts ein gelber Pokéball
  (152, 140, 54) zwischen y 966 und 1027 (x 1486–1522). In diesem Rechteck kommt er auf
  0,31–0,35 bei 4 fertigen Boxen und auf 0,0 bei 3 getippten. Als Pflicht-Merkmal würde er
  Halbsätze sicher ausschließen. Er fehlt aber vermutlich bei Ja/Nein-Fragen, und die
  neue Regel reicht im Mitschnitt. Meldungen und Kampfbox haben keinen solchen Ball.

## 20.12.2026, 11:29–12:12 — Zelda: Ocarina of Time, Remake für Switch 2 (Issue #40)

Zwei Mitschnitte (nicht versioniert), im Takt 1,0 s über den Dienst, beim echten Spielen:
`aufnahmen/20261220-1130-ocarina` (888 Bilder) und `-1145-ocarina` (die ersten 1.505 Bilder).
Beide als Übersichten von Hand gesichtet.

- **Treffer des Profils** (2.393 Bilder, `merkmale_pruefen` auf jedem Bild): kein Fehlgriff, kein
  fertiger Text übersehen.

  | Bereich | Bilder | Beispiele |
  |---|---|---|
  | Dialogbox | 423 | Steintafel, Navi, Darunia, Kepora Gebora |
  | Antworten | 274 | „Auf geht's!“ / „Noch nicht…“ |
  | Zurufe (Kasten ohne Knöpfe) | 12 | „Danke für alles!“, „Warte mal, Link!“ |
  | Fundtexte (ohne Kasten) | 39 | Bombentasche, Deku-Schild, Goronenrubin |

- **Abstände der Merkmale:**

  | Merkmal | Treffer | sonst höchstens |
  |---|---|---|
  | Knopf Ausblenden (L) | 0,41–0,74 | 0,18 in Menüs; 1,0 bei weißer Blende, dann ist auch die Lücke daneben hell |
  | Knopf Gesprächs-Log (Y) | 0,53–0,74 | 0,70 in den Menüs: dort sitzt „Zurück (B)“ an derselben Stelle |
  | Ober- und Unterkante zusammen (Zurufe) | ab 0,76 | 0,34 |
  | Pfeil der Fundtexte | 0,66–0,99 | 1,0 auf Goronenhaut und goldenem Boden, darum die Ausschlüsse |
  | Gold über oder gelbe Haut neben dem Pfeil | 0,0 | schließt alle 22 Verwechslungen des zweiten Mitschnitts aus |

- **Helligkeit schwankt mit der Szene:** Der Y-Knopf misst (195, 196, 181) in der Höhle und
  (238, 244, 229) im Licht, Text bis (244, 246, 252). Das erste Profil, nur aus der Höhle,
  verpasste Navis Kasten in heller Umgebung ganz.
- **Bewegtes Bild hinter dem Kasten:** Vergleich desselben fertigen Textes mit dem ersten Bild,
  42 Bilder in Navis Gespräch, während die Kamera fährt:

  | Verglichen wird | gleich | Tippschritte als neu erkannt |
  |---|---|---|
  | ganzer Ausschnitt (bisher) | 0 von 42 | alle |
  | nur Pixel ab 130 im hellsten Kanal | 0 von 42 | alle |
  | ab 150 | 42 von 42 | alle |
  | ab 170 | 42 von 42 | alle |
  | ab 185 | 42 von 42 | alle |

  Daraus `schrift_ab: 160`. Im Nachspiel mit echter Texterkennung kam Navis erster Satz 1 statt 6
  Bilder nach dem fertigen Text, die Steintafel 1 statt 4 Bilder nach dem Erscheinen.
- **Live am Fernseher:** 11:47–12:11 gab es 17 Ansagen, 16 davon gewollt. Kepora Geboras 7 Sätze
  (12:10:25–12:11:21) kamen je genau einmal, trotz Kameraschnitten. Die Antwort kam nach der Frage
  (12:00:24 und 12:00:29).
- **Ein Fehlgriff live, behoben:** Um 12:04:00 las der Vorleser einen Untertitel („Dieser
  vermaledeite Gerudo …“), weil Darunias Bart und Bauch an der Stelle des Pfeils dessen Farbe
  hatten.
- **Zwischensequenzen:** Laut Nintendos Produktseite vollständig vertont, auch auf Deutsch. Ihre
  Untertitel haben weder Kasten noch Pfeil noch Knöpfe und bleiben stumm. Ob einzelne Szenen
  unvertont sind, ist nicht geprüft; der Dienst hört den Spielton nicht.
- **Erkennung (RapidOCR im Container):** 66–378 ms. Gelegentlich fehlt ein Leerzeichen
  („wohlstecken“, „scheint,als“), die Aussprache leidet kaum.
- **Grenze:** Wer weiterdrückt, bevor der fertige Text etwa eine Sekunde steht, hört ihn nicht.

## 20.12.2026, 19:07–19:45 — Falsch gesprochene Texte: drei Punkte, Ziffern, Buchstabe am Ende (Issue #42)

Anlass: In Ocarina klangen Texte „falsch“, vor allem mit drei Punkten. Geprüft an Sätzen aus dem
Verlauf von 12:39–13:13 und an nachgebauten. Pocket (Stimme `mann`, im Container) sprach jeden Satz
mehrfach, Whisper large-v3-turbo (CPU, int8) las ihn zurück, zusammen 716 Proben vor der Änderung.
Auffällige Ansagen sind einzeln nachgelesen. Namen wie „Skulltula“ schreibt Whisper anders, das
zählt nicht als Fehler.

**Was Pocket falsch macht:**

| Eingabe | Ergebnis | Abhilfe | danach |
|---|---|---|---|
| Ziffern: „7 Symbole“, „6 Symbole“, „20 Bomben“, „150 Rubine“ | 64 von 64 Ansagen falsch: „Kombole“, „Gaskörbomben“, „Crude Corp.“, oder die Zahl fehlt | Zahl als Wort | 40 von 40 richtig |
| drei Punkte vor einem kleinen Wort: „Also... ich... weiß nicht so recht...“ | 9 von 12 brechen ab („Also.“) | Komma | 0 von 12 |
| dasselbe: „Einen... gruseligen Hinweis, vielleicht?“ | 7 von 24 brechen nach „Einen“ ab | Komma | 0 von 24 |
| drei Punkte vor einem großen Buchstaben, sechs Sätze: „Das ist... Ganondorf!“ | 1 von 90 bricht ab | bleibt so; Komma verschluckte dafür 1-mal das erste Wort | – |
| drei Punkte am Ende: „unseren Fluch zu lösen...“ | unauffällig | bleibt so | – |
| das Zeichen „…“ statt drei Punkten | „Einen… gruseligen Hinweis“ bricht 6 von 6 Mal ab, „mit dem Chef…“ wird „Schäfek“, „Scheffernschirm“ | drei einzelne Punkte | wie oben |
| „Hm? Ich heiß doch Bodo...“ | „Hm“ fehlt meist oder wird „Mich“, „Nee“ | keine gefunden: weder „Hm,“ noch „Hmm?“ hilft | – |

Der Tokenizer von Pocket zerlegt „...“ in drei einzelne Punkte und „…“ in drei unbekannte Bytes.

**Was die Texterkennung falsch macht** (47 Ansagen im Verlauf):
- 6-mal ein einzelnes „C“ oder „G“ hinter dem letzten Satz, zu hören als „C“ oder „Geh“ (8 von 12
  Ansagen). Woher das Zeichen kommt, ist offen: Der Pfeil unter dem Kasten ist es nicht, ihn liest
  die Erkennung als „V“ oder „Y“. In den Mitschnitten vom Vormittag kommt es nicht vor.
- 3-mal „..“ statt „...“, je 1-mal fehlt das Leerzeichen nach einem Komma und vor einem
  Großbuchstaben („derSuche“). Alles glättet jetzt `saeubern` (`vorleser/ocr.py`). Verschluckte
  Leerzeichen vor kleinen Buchstaben („dirgelingen“) bleiben.
- 13:10–13:12: drei Ansagen einer Einblendung des Fernsehers („… die Taste … auf der
  Fernbedienung … Anzeigen/verbergen“) als Dialogbox. Offen, weil es kein Bild davon gibt. Beim
  nächsten Mal steht es im Protokoll.

**Nachher, mit dem echten Code** von der rohen Erkennung bis zum Ton, 7 Sätze je 12-mal: 0 von 84
brechen ab, alle 36 Zahlen richtig, kein Buchstabe mehr am Ende (0 von 12). „Hach... Man hat's nicht
leicht mit dem Chef...“ klingt in 3 von 12 Ansagen noch verwaschen.

**Protokoll:** Ein Probedienst bekam statt des Fernsehers 112 und 70 Bilder aus den Mitschnitten, mit
echter Erkennung und Stimme. Je Ansage 0,3 MB Bild und 0,05 MB Ton je Sekunde. „Angezeigte neu
lesen“ las 11 von 11 Bildern gleich.

## 21.12.2026, 04:15–12:00 — Stimmproben der Hauptfiguren aus der Synchro (Issue #19)

Sechs Folgen *Dragon Ball Z Kai* mit deutscher Tonspur (Folgen 2, 5, 16, 23, 26 und 36),
`experimente/stimmproben_aus_folgen.py`, § „Stimmproben automatisch aus Folgen der Synchro“ in
`docs/05-stimmen.md`. Das GPU-Tor war die ganze Zeit zu, weil ein Spiel lief. Darum lief alles auf
der CPU, und Whisper über LiteLLM fiel aus.

- **Dialog abtrennen:** `dialogue-extract --profile cpu --quality high` (BS-RoFormer), Prozess auf
  Priorität „Leerlauf“: 7–10 min je Folge von 23 min.
- **Text:** die deutschen Untertitel statt Whisper. Wie weit sie von der Synchro abweichen, zeigt
  das Zurücklesen der Proben: inhaltlich gleich, im Wortlaut anders.
- **Sprecher:** 1.582 Äußerungen ab 1 s, TitaNet auf der CPU, ein Lauf von rund 1,5 min.
  Geclustert mit Cosinus-Abstand 0,6. Die sechs Figuren ließen sich an den Beispielsätzen
  zuordnen, dazu Raditz, Erzähler, Bulma, Meister Kaio, Zarbon, Yajirobi, Gott, Chichi und
  Namekianer als eigene Cluster. Den größten Cluster mit rund 410 s hat Vegeta.
- **Proben**, je Figur ein durchgehender Take, WAV 24 kHz mono 16 bit, −20 dBFS RMS (Vegeta
  −23 und Freezer −21 dBFS, weil die Spitze auf 0,9 begrenzt ist):

| Figur | Folge | Länge | Musik unter der Stimme | Tonlage (Median) | Fenster der Figur (Probe) |
|---|---|---|---|---|---|
| Son-Goku | 2 | 10,4 s | −30,6 dB | 216 Hz | 12 von 12 |
| Vegeta | 23 | 11,7 s | −11,4 dB | 147 Hz | 14 von 14 |
| Piccolo | 5 | 12,3 s | −13,9 dB | 161 Hz | 15 von 15 |
| Kuririn | 23 | 10,4 s | −19,4 dB | 183 Hz | 12 von 12 |
| Son-Gohan (Kind) | 36 | 6,0 s | −13,7 dB | 385 Hz | 6 von 6 |
| Freezer | 23 | 14,0 s | −8,8 dB | 153 Hz | 17 von 17 |

  „Fenster der Figur“: 1,5-s-Fenster der Probe, deren TitaNet-Embedding der Mitte dieser Figur
  am nächsten liegt, unter elf Sprecher-Mitten.
- **Zurückgelesen** mit Whisper large-v3-turbo (CPU, int8, wie `stimmen_pruefen.py`): Jede Probe
  ist ein Satz, der zur Figur passt, und endet auf einem ganzen Wort. Gokus Probe hört dabei
  mitten im Satz auf, und er ist darin wütend.
- **Klon:** Pocket sprach über `probe.wav` des Dienstes, TV still, je Stimme
  „Hallo! Schön, dass du da bist. Wollen wir zusammen weiterspielen? Der nächste Kampf wartet
  schon auf uns.“

| Stimme | Wortfehlerrate | Fenster der Figur (Klon) |
|---|---|---|
| goku | 0,24 | 6 von 8 |
| vegeta | 0,47 beim ersten Mal (bricht nach „Der“ ab), 0,18 beim zweiten | 6 von 6 (erstes Mal) |
| piccolo | 0,24 | 8 von 8 |
| krillin | 0,18 | 9 von 9 |
| gohan | 0,35 | 6 von 8, der Rest bei Bulma |
| freezer | 0,18 | 6 von 8 |
| `mann` (Grundstimme, zum Vergleich) | 0,71 (wiederholt „Der Nen…“ sechsmal) | – |

  Alle Klone machen aus „Schön, dass“ etwas wie „Schönen, dass“, und „nächste“ kommt selten
  ganz. Das liegt am Satz, nicht an den Proben: `mann` scheitert an derselben Stelle.
  Für Gohan und Freezer gewann je die zweitbeste Probe. Mit der besten lag der Klon in 3 von 9
  bzw. 6 von 10 Fenstern bei der Figur.
- **Nicht geprüft:** wie es am TV klingt, und ob das Spiel die Namen so schreibt. Gesehen sind
  nur „Son-Gohan“ und „Son-Goten“. Zugeordnet sind darum auch „Goku“, „Gohan“, „Krillin“ und
  „Kuririn“.

## 24.12.2026 — Abrisse des TV-Kanals (Issue #21) und Durchspielen

**Suche in den vorhandenen Protokollen:**
- `protokoll/tv.log` ist seit dem 21.12.2026, 00:46, leer (0 Byte): kein Abriss, aber auch keine Ansage,
  der Kanal wurde nicht benutzt.
- Die drei Mitschnitte über den Dienst (15. und 20.12., 498, 888 und 1.633 Bilder, zusammen rund 55 min
  Spiel) haben keine Lücke über 3 s, also keinen Abriss. Sieben Fehler am 20.12. um 12:02:59 und 12:09:54
  betreffen die HTTP-Verbindung zum Dienst, nicht die zum TV.
- Der Code vom 13.12. (95f7573) beendete den Kanal bei einer ausbleibenden Antwort nicht selbst. Es war
  also ssh oder der Helfer. Das Muster „erst keine Antwort, dann Ende, nach 1 s wieder da“ passt zu ssh,
  das nach 30–45 s Schweigen aufgibt. Belegen lässt sich das nicht mehr, die Ausgabe von damals fehlt.

**Folge:** Ein Aussetzer im Netz lässt sich hier nicht verhindern, nur schnell überstehen. Erkannt wird er
jetzt nach höchstens 6 + 3 s statt nach 30–45 s (Tests mit nachgestellter toter Leitung, am TV noch nicht
gemessen). Dabei fiel ein echter Fehler auf: Ein unlesbarer Rahmen beendete den Lesefaden still, der
Kanal galt weiter als verbunden, und bis zum Neustart blieb jede Box stumm.

**Durchspielen** mit `experimente/spielprobe.py` (gezeichnete Dialogbilder, Attrappen, kein Ton), Schwere
1 = Vorlesen fällt aus, 2 = stört bei jeder Box, 3 = kostet beim Einrichten Zeit:

| Schwere | Reibung | Stand |
|---|---|---|
| 1 | Box bleibt stumm, die Seite sagt nur „liest mit“ | „Warum liest er nicht?“ |
| 1 | Zu schmaler Textbereich gilt als „Box erkannt: wird vorgelesen“, das Satzende fehlt | Warnung und „Bereich vergrößern“ |
| 2 | Getippter Text fängt ohne den Haken bei jedem Stück von vorn an | merkt es selbst |
| 2 | „Stimme stoppen“ verliert den Satz, keine Pause | Pause, Weiter, Nochmal |
| 2 | Kein Tempo | 70–150 % |
| 2 | Keine Lautstärke der Stimme | 30–200 % |
| 2 | Falsche Stimme: Figur weit unten suchen, dort steht womöglich ein anderes Spiel | Auswahl an der letzten Ansage |
| 2 | Ton nur am Fernseher | auf dem Gerät mit der Web-Seite |
| 3 | Beim ersten Start keine Anleitung, keine Prüfung der Verbindung | „Erste Schritte“ |
| 3 | Wechsel des Spiels verwirft ungespeicherte Bereiche ohne Rückfrage | Rückfrage |
| 3 | Fehlt die Box ein einzelnes Bild lang (Lichtblitz), wird sie von vorn gelesen | offen |
| 3 | Die Oberfläche bearbeitet nur den ersten Bereich eines Profils | offen, steht in `03-spielprofil.md` |
| 3 | Fachwörter wie „Merkmal“, „Toleranz“, „Mindestanteil“ | offen |

Tempo und Lautstärke kosten 3 ms Rechenzeit je Sekunde Ton (Ryzen 9 7950X3D). Wie Pocket mit 80 %
oder 130 % klingt, hat noch niemand gehört.

## Übernommen aus Nachbarprojekten (nicht hier gemessen)

| Was | Wert | Quelle, Datum |
|---|---|---|
| Fish Speech S2-Pro, warmer Referenz-Cache | 0,45–0,72× Echtzeit | Jarvis `docs/WYOMING.md`, 29.10.2026 |
| Fish Speech VRAM | 20–26 GB | Jarvis `configs/conversation.yaml`, 02.09.2026 |
| Pocket-TTS `german` int8, CPU | erster Ton 0,06 s, Faktor ~0,2, Streaming; Stimmklon „kaum ähnlich" | Jarvis `docs/TTS_VOICE_CLONING.md`, 29.10.2026; hier am 13.12.2026 nachgemessen (oben) |
| TV-Sprachausgang `ptts` | senkt den TV-Ton während der Ansage auf 0 %, danach zurück auf 100 % | `D:\repos\lg-c2-webos\README.md`, 19.09.2026, auch mit Ohren bestätigt |
| TV-CPU | 4× A76 auf 1,4 GHz, 32-bit-Userland, ~10× langsamer als ein PC | `D:\repos\lg-c2-webos\README.md`, 12.09.2026 |
