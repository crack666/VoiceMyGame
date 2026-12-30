# Phase 3: Spec-Lock — Architektur der ersten Version

Stand 13.12.2026. Gewählt ist Weg A mit Spielprofil und Web-Oberfläche
([02-tradeoffs.md](02-tradeoffs.md) § Gewählt). Alle Werte, auf die sich die Entscheidungen
stützen, stehen mit Datum in [messungen.md](messungen.md). Arbeitspaket: Issue #11.

## Überblick

```
LG C2 (root)                              crackdesk, Docker-Container „spiel-vorleser"
┌──────────────────────┐   ein SSH-Kanal  ┌──────────────────────────────────────────┐
│ tv_helfer.py         │◄────────────────►│ tv.py        Kanal, Neuaufbau bei Abbruch │
│  Screenshot (luna)   │                  │ ablauf.py    Takt, Merkmal, Änderung,     │
│  Vordergrund-App     │                  │              Abbruch, Verlauf             │
│  pacat → ptts        │                  │ ocr.py       PP-OCRv6 small (RapidOCR)    │
└──────────────────────┘                  │ stimme.py    Pocket-TTS klein, int8       │
                                          │ web.py       FastAPI, Port 8770           │
              Handy / PC im Heimnetz ────►│ static/      eine Seite, ohne Build       │
                                          └──────────────────────────────────────────┘
```

## Entscheidungen

| Frage | Entscheidung | Warum |
|---|---|---|
| Wo läuft der Dienst? | **Docker-Container auf crackdesk**, `docker compose` aus dem Repo, nur bei Bedarf gestartet (`restart: "no"`, seit 29.12.2026; bis dahin stand hier „Neustart `unless-stopped`“). Start `docker compose up -d`, Ende `docker compose stop`, mit 30 s Frist (seit 30.12.2026, davor Dockers 10 s; das Beenden kann rund 10 s dauern) | Docker Desktop veröffentlicht Ports an den LAN-Schnittstellen vorbei an der Windows-Firewall (TheVault `Patterns/Ollama-Context-Budget.md`, gemessen 31.08.2026). Ein Prozess in WSL wäre ohne `netsh portproxy` plus Firewall-Regel (beides Admin) vom Handy aus nicht erreichbar, und ein nativer Windows-Prozess bräuchte die Firewall-Regel. |
| GPU? | **Nein**, alles CPU | Weg A. Kein GPU-Tor, das Vorlesen fällt nie aus, weil am PC gespielt wird. |
| Texterkennung | **PP-OCRv6 small** über RapidOCR, `Det.limit_type: max` | 0/157 Wortfehler, 0,15 s (#3). Windows-OCR fällt im Linux-Container weg. Die Modelle werden beim Bau ins Image geladen. |
| Stimme | **Pocket-TTS `german` int8**, Stimmvorlage Thorsten (Piper) | Entscheidung des Menschen. Das gesperrte HF-Modell kommt schreibgeschützt aus dem HF-Cache in WSL, im Container gilt `HF_HUB_OFFLINE=1`. Der Container braucht keinen Token. |
| Stimme je Figur | Der Name im Feld `sprecher` wird mitgelesen. `stimmen` im Profil ordnet ihn einer Vorlage zu: `mann` (Thorsten), `frau`, `kind`, `alt`. Pocket liest alle Vorlagen beim Start ein. | Wunsch des Menschen, optional (#18). Ein Name kostet 30–60 ms Erkennung. Das Wechseln der Stimme kostet nichts, Pocket nimmt den vorbereiteten Zustand. Die Vorlagen sind mit OmniVoice entworfen, damit nichts heruntergeladen werden musste. Originalstimmen der Figuren: #19. |
| Stille am Satzanfang | wird abgeschnitten (Schwelle 0,02) | spart 0,27–0,47 s, ohne sie halten die ~1,5 s nicht (Muss 1) |
| Weg zum TV | **ein stehender SSH-Kanal** zu `tv_helfer.py`. Screenshots holt crackdesk auf Anfrage, Ansagen gehen gerahmt als PCM | Kanal warm 0,12 s bis zum Ton, Abbruch 0,05 s (#4). Kein neuer SSH-Aufbau je Bild. |
| Abriss des Kanals | stderr von ssh und Helfer zeilenweise ins Log, dazu der Exit-Code von ssh; der Logger `vorleser.tv` schreibt zusätzlich nach `protokoll/tv.log` (1 MB × 5). Der stehende Kanal läuft mit `LogLevel=INFO`, das Hochladen weiter mit `ERROR`. | Zwei Abrisse am 13.12.2026 ohne Grund, weil stderr verworfen wurde (#21). ssh meldet „Timeout, server … not responding“ nur auf INFO. Das Container-Log geht beim Neuaufbau verloren, die Datei nicht. Seit 24.12.2026 höchstens 300 Zeichen je Zeile, Wiederholungen zusammengefasst; Spieltexte gehen nie über stderr. |
| Tote Leitung | Bleibt eine Antwort 6 s aus, fragt der Dienst den Helfer selbst (Befehl `P`, 3 s). Antwortet er, hängt nur die Bildaufnahme („liefert gerade kein Bild“), Kanal und Ansage bleiben. Sonst gilt die Verbindung als tot und wird sofort neu aufgebaut. Abriss und Wiederaufbau stehen als Banner und im Verlauf. | ssh merkt es erst nach 30–45 s (`ServerAlive` 15 s × 2), so lange blieb jede Box stumm (#21, 24.12.2026). |
| Ansage nicht gehört | Reißt der Kanal mitten in der Ansage ab oder schaltet jemand mittendrin vom HDMI-Eingang weg, wird die Box von vorn gelesen, falls sie danach noch steht (nach einem Abriss je Text nur einmal). Solange Texterkennung oder Stimme noch laden, gilt keine Box als gelesen. | Bis 23.12.2026 blieb die Box in diesen Fällen stumm, der Verlauf nannte sie trotzdem „vorgelesen“. |
| Pause | hält mitten im Satz an und setzt an der leisesten Stelle der 1,5 s davor fort. Die Stimme rechnet weiter, der Rest wird aufgehoben. Klickt der Spieler in der Pause weiter, verfällt er. Wer drückt, während gerade erkannt wird, hört die Box erst nach „Weiter“ (bis 26.12.2026 begann sie trotz Pause). Auf einem anderen Gerät zählt nur, was dort schon spielte, nicht die Rechenzeit davor. | Durchspielen am 24.12.2026: Anhalten hieß, den Satz zu verlieren. |
| Tempo, Lautstärke | rechnet der Dienst auf dem fertigen Ton (`vorleser/klang.py`): 70–150 % per WSOLA ohne andere Tonhöhe, 30–200 % mit weicher Begrenzung. Für alle Spiele, `profile/einstellungen.json`. Bei 100 % bleibt der Ton bitgleich. | Pocket kennt beides nicht. |
| Ton auf einem anderen Gerät | „Ton: auf diesem Gerät“ schickt die Ansagen als WAV an die offene Web-Seite, der TV bleibt still. Gilt bis zum Neustart. | Kopfhörer am Handy oder PC. Die Ansage beginnt dort erst, wenn sie ganz erzeugt ist. |
| SSH-Schlüssel | `~/.ssh/id_ed25519` aus WSL, schreibgeschützt eingehängt; `known_hosts` streng | Der TV kennt nur diesen Schlüssel. Ein eigener Schlüssel wäre eine Änderung am TV, die nicht nötig ist. |
| Box da? | alle Merkmale des Bereichs erfüllt, kein Ausschluss-Merkmal da | 20/20 Testfälle (#7). Ausschluss seit #22: Zelda-Menüs haben dieselben grauen Felder wie die Box, aber auch eine Leiste, die der Dialog nie hat. |
| Halb durchsichtige Box | Merkmal-Art `kante`: Anteil der Spalten, in denen die Box den Hintergrund auf höchstens `faktor` abdunkelt | Die Farbe einer durchsichtigen Box hängt vom Hintergrund ab. In Zelda traf das Grau Inventar (49–51 %) und Gras (bis 94 %) besser als manche Dialoge (39 %). Das Abdunkeln an Ober- und Unterrand ist fest: Dialog 86–98 % der Spalten, Inventar 43/50 %, offene Welt bis 28 % (#22, `messungen.md`). |
| Antwortliste | Bereich mit `auswahl`: liest nur den hell umrahmten Eintrag, neu bei jedem Pfeilstand. Er wartet, bis eine andere Ansage zu Ende ist und keine andere Box mehr auf `stabil_bilder` wartet. | Wunsch des Menschen (#25): Ein Kind, das nicht liest, weiß sonst nicht, was es wählt. Die ganze Liste bei jedem Erscheinen wäre zu lang. Ohne Warten schnitt die Antwort die Frage ab, und die Frage danach die Antwort (Mitschnitt 13.12.2026 23:10). |
| Profil schärfen | Galerie je Spiel in `testdaten/<profil>/`, angelegt in der Web-Oberfläche, geprüft von `pytest` | Wunsch des Menschen (#23). Ein Profil aus einem Screenshot kennt keine Menüs. Liegen die Bilder bei den Testdaten, fällt eine spätere Änderung am Profil, die ein Menü wieder durchlässt, im Test auf. |
| Neue Box? | Fingerabdruck des Textbereichs (64×16 Graustufen) weicht um mehr als 4 Grauwerte im Mittel ab, oder mindestens 5 Zellen weichen um mehr als 35 ab | Die OCR schwankt zwischen fünf Fassungen derselben Box, die Pixel nicht (Mitschnitt #2). Die Zellen kamen mit Pokémon dazu (#35): Ein paar getippte Buchstaben oder eine Meldung, die nur Name und Zahl tauscht, bleiben im Mittel unter 4. Gleicher Text hat höchstens 2 solche Zellen, anderer mindestens 10 (vier Mitschnitte, 15.12.2026). Mit dem Profilfeld `schrift_ab` zählt nur die helle Schrift, für halb durchsichtige Kästen vor bewegtem Bild (#40, Zahlen in `messungen.md`, 20.12.2026). |
| Nichts doppelt | Der erkannte Text wird normalisiert mit dem zuletzt gelesenen verglichen; ä/a, ö/o, ü/u, ß/b, l/I/1 und O/0 gelten als gleich. Wächst der Text in derselben Box, wartet der Bereich ab dann auf Stillstand, auch bei `stabil_bilder: 1` (bis zum nächsten Einschalten). | Muss 6. Fängt auch Fingerabdruck-Ausreißer ab. Bis 24.12.2026 fing getippter Text ohne den Haken im Profil bei jedem Stück von vorn an. |
| Abbruch | wenn die Box verschwindet oder eine neue Box kommt; **keine Warteschlange** | Muss 5. Eine Warteschlange liefe dem Bild hinterher, das Kind sähe Box 4 und hörte Box 2. Wer weiterklickt, will weiter. Boxen, die schneller als im Takt weggeklickt werden, bleiben ungelesen. Ein Abbruch hält auch Pocket an (`stop`), sonst rechnete es neben der nächsten Ansage im selben Modell weiter. Abgebrochen wird erst, wenn die Erkennung neuen Text bestätigt (0,15 s): Der Hintergrund scheint durch die halb durchsichtige Box und bewegt den Fingerabdruck auch ohne neuen Text (Mitschnitt, 13.12.2026). |
| Halbsätze | Wartet `stabil_bilder` Bilder (Profilfeld, Standard 1) mit gleichem Fingerabdruck | Dragon Ball blendet ganze Boxen ein, die Merkmale fehlen dabei (#7). Zelda tippt den Text in 1–2 s und setzt 2: Während des Tippens springt der Fingerabdruck um 10–24 je Bild, danach bleibt er unter 2,5 (Ausreißer 8). Ohne das kamen bis zu vier Ansagen je Box (#22). |
| Nur auf Wunsch | Nach dem Start ist das Vorlesen **aus**; es läuft nur, solange die Vordergrund-App mit `com.webos.app.hdmi` beginnt (alle 10 s geprüft) | Muss 7 |
| Verlauf | die letzten 50 Ereignisse im Speicher | reicht für „was wurde eben gelesen" (Muss 9) |
| Protokoll | jede Ansage mit Screenshot, Text und dem erzeugten Ton in `protokoll/` (gitignored), 7 Tage und höchstens 2 GB, beides in `.env` einstellbar | Wunsch des Menschen (#42). Ob falsch gelesen oder falsch gesprochen wurde, war aus dem Verlauf nicht zu klären: kein Bild, nach 50 Ereignissen oder einem Neustart weg. Der Ton gehört dazu, weil Pocket bei jeder Ansage anders würfelt. Eine Ansage braucht etwa 0,3 MB Bild und 0,05 MB Ton je Sekunde. Geschrieben wird in einem eigenen Faden; ein Schreibfehler landet im Log und hält das Vorlesen nicht auf. Das Container-Log ist auf 3 × 10 MB begrenzt (seit 23.12.2026, wirkt ab dem nächsten `docker compose up -d`). |
| Profile | YAML unter `profile/`, eingehängt mit Schreibrecht | Die Web-Oberfläche speichert dorthin, Git versioniert sie. |
| Galerie | `testdaten/` eingehängt mit Schreibrecht | Die Web-Oberfläche legt Galeriebilder dorthin, Git versioniert sie. Nach dem Ziehen dieses Stands `docker compose up -d` statt `restart`, weil der Mount neu ist. |
| Zugang | ohne Anmeldung, nur im Heimnetz | wie die anderen Hausdienste. Wer im WLAN ist, kann alles, was die Oberfläche kann: Ansagen auslösen, Profile und eigene Stimmen ändern, Screenshots und Protokoll ansehen. (Bis 23.12.2026 stand hier „kann eine Ansage am TV auslösen, mehr nicht“; das galt nur für die erste Version.) Fremde Webseiten im Browser eines Geräts kommen nicht heran: Der Dienst antwortet nur unter IP-Adresse, einfachem Rechnernamen, Heimnetz-Endung (`.local`, `.fritz.box` …) oder einem Namen aus `VORLESER_HOSTS`, und schreibende Anfragen mit fremdem `Origin` lehnt er ab. Aufrufe ohne `Origin` (curl, Home Assistant) gehen wie bisher. |

## Ablauf je Takt (Vorlesen an)

1. Screenshot vom TV holen (0,53 s).
2. Für jeden Bereich des Profils die Merkmale prüfen (< 1 ms).
   - Fehlen sie, läuft aber eine Ansage dieses Bereichs, wird sie abgebrochen.
3. Ist die Box da, wird der Fingerabdruck des Textbereichs gebildet.
   - Gleicht er dem zuletzt gelesenen, passiert nichts.
   - Ist er neu und `stabil_bilder`-mal gleich, wird gelesen.
4. Lesen:
   - laufende Ansage abbrechen
   - Text erkennen (0,15 s)
   - Ist der Text leer oder gleich dem zuletzt gelesenen, wird nicht gesprochen.
   - Sonst sprechen: Pocket streamt, crackdesk schneidet die Anfangsstille ab und schickt PCM in den Kanal.

Das nächste Bild wird geholt, während die Ansage läuft. Die Stimme rechnet in einem eigenen
Faden.

## Schnittstelle der Web-Oberfläche

| Methode und Pfad | Was |
|---|---|
| `GET /` | die Seite |
| `GET /api/zustand` | aktives Profil, TV erreichbar, Vordergrund-App, Verlauf |
| `POST /api/screenshot` | holt ein Bild vom TV; `GET /api/screenshot.jpg` liefert es |
| `GET /api/profile`, `GET/PUT /api/profile/{id}` | Profile lesen und speichern; `PUT …/neu` legt eins an und antwortet mit 409, wenn es den Namen schon gibt |
| `POST /api/merkmal` | mittlere Farbe eines Rechtecks im letzten Bild, Vorschlag für Toleranz und Mindestanteil; mit `art: kante` stattdessen dunkle Hälfte und Faktor |
| `POST /api/pruefen` | Profil (auch ungespeichert) gegen das letzte Bild: Merkmale, Box da, erkannter Text, Dauer |
| `GET/POST /api/galerie/{id}` | Galerie eines Profils lesen; den letzten Screenshot mit `erwartet` (Bereich oder `null`) ablegen |
| `GET/PUT/DELETE /api/galerie/{id}/{bild}` | ein Galeriebild (`?klein=1`: Vorschau), `erwartet` ändern, löschen |
| `POST /api/galerie/{id}/{bild}/laden` | macht das Galeriebild zum letzten Screenshot, zum Aufziehen von Merkmalen |
| `POST /api/galerie/{id}/pruefen` | Profil (auch ungespeichert) gegen alle Galeriebilder, ohne OCR |
| `GET /api/protokoll?tag=&profil=&suche=&ab=&anzahl=` | Ansagen, die neueste zuerst, dazu Tage, Zahl der Treffer und Platzbedarf (#42) |
| `GET /api/protokoll/{id}/bild.jpg`, `…/ton.wav` | der Screenshot (`?klein=1`: Vorschau) und der Ton, der zum TV ging |
| `GET /api/protokoll/{id}/neu.wav?stimme=&text=` | denselben Text noch einmal sprechen, als WAV für den Browser; der TV bleibt still |
| `POST /api/protokoll/{id}/lesen` | das Bild mit dem heutigen Profil neu lesen: Box da, Text, gleich wie damals |
| `POST /api/protokoll/{id}/galerie` | Bild in die Galerie des Spiels legen, `box: true` oder `false`; dort bleibt es über das Aufräumen hinaus |
| `POST /api/probe` | spricht einen Text am TV |
| `POST /api/pause` | `{an}`: mitten im Satz anhalten, dort weiterlesen |
| `POST /api/nochmal` | die letzte Ansage noch einmal, mit der Stimme, die jetzt für die Figur gilt |
| `POST /api/warum` | warum gerade nichts zu hören ist: Grund und Rat in Alltagssprache; holt dafür ein Bild |
| `POST /api/klang` | `{tempo, lautstaerke, ausgabe: tv oder geraet}`, jedes einzeln möglich |
| `GET /api/mithoeren?nr=&gilt=`, `GET /api/mithoeren/{nr}.wav` | für die Seite, die statt des TVs spricht: wartet bis zu 5 s auf eine neue oder abgebrochene Ansage; der Ton dazu |
| `POST /api/tv/pruefen` | Verbindung aufbauen und fragen, was vorne läuft; ohne Ton und Bild |
| `POST /api/still` | bricht die laufende Ansage ab, das Vorlesen bleibt an |
| `POST /api/an`, `POST /api/aus` | Vorlesen mit einem Profil ein- bzw. ausschalten |
| `POST /api/bereich` | einen Bereich eines Profils an- oder abschalten (`id`, `bereich`, `an`), sofort und über Neustarts (`profile/schalter.json`) |
| `GET /api/stimmen` | Grundstimmen und eigene Stimmen mit Länge und ob Pocket sie geladen hat |
| `POST /api/stimmen/{name}` | eigene Stimme hochladen oder ersetzen; Rumpf WAV 16 bit, 2–30 s. Pocket liest sie sofort ein (`eigene-stimmen/`, #33) |
| `DELETE /api/stimmen/{name}` | eigene Stimme löschen, auch aus allen Zuordnungen |
| `GET /api/stimmen/{name}/probe.wav?text=` | einen Satz mit dieser Stimme als WAV, für den Browser; der TV bleibt still |
| `GET /api/zuordnung/{id}` | je Figur die Stimme, die gerade gilt, und woher (`eigen`, `figur`, `muster`, `standard`); gehörte Figuren zuerst |
| `POST /api/zuordnung/{id}` | `{figur, stimme}` oder `{standard: true, stimme}`; `stimme: null` heißt wieder wie im Profil. Gilt sofort (`profile/stimmen.json`) |

## Prüfen

- `pytest` mit Attrappen für TV (Bilder aus `testdaten/`, Ton wird nur gezählt) und Stimme.
  Kein Test spielt etwas auf `ptts`.
- Am echten TV: Screenshot und Texterkennung sind unsichtbar und dürfen jederzeit laufen.
  Ansagen nur nach Bescheid im Chat (`CLAUDE.md`).

## Nicht in der ersten Version

- Stimmen je Figur gibt es inzwischen (#18, #33), siehe die Tabelle oben. (Bis 23.12.2026 stand hier
  noch „Sprecher erkennen und eigene Stimmen je Figur (Soll)“.)
- Profil von selbst vorschlagen (Soll).
- Schalten per Jarvis oder Home Assistant (Soll). Die Schnittstelle `POST /api/an` ist dafür
  schon da.
