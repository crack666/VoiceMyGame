# Stimmen: Engines, Messungen, Sprachproben

Hier steht gesammelt, was wir über Sprachausgabe wissen, für den Fall, dass die Engine
wechseln soll. Die Rohdaten mit allen Bedingungen stehen in `docs/messungen.md`; jede Zahl
hier nennt ihr Datum und ihren Abschnitt dort.

## Was gerade läuft

- **Pocket-TTS 4.0.1** (Kyutai), Modell `german`, int8, auf der CPU. Entscheidung des
  Menschen am 13.12.2026, Begründung in `docs/02-tradeoffs.md` § Gewählt.
- **Vier Grundstimmen** in `stimmen/` (Issue #18):
  - `mann`: ein mit Piper gerenderter Thorsten-Satz (Thorsten-Voice, CC0), 4,9 s.
  - `frau`, `kind`, `alt`: entworfen mit OmniVoice am 13.12.2026, je 8,7 s.
- **Eigene Stimmen** aus der Web-Oberfläche liegen in `eigene-stimmen/` (gitignored, #33).
- **Welche Figur welche Stimme bekommt**, legt das Spielprofil fest (`stimmen:` in
  `docs/03-spielprofil.md`). In der Web-Oberfläche lässt sich das je Figur überschreiben.
  In Dragon Ball klappte die Zuordnung über den mitgelesenen Namen laut dem Menschen
  „schon recht gut“ (15.12.2026).
- **Dragon Ball mit Stimmen aus der Synchro** (#19): Seit dem 21.12.2026 sprechen Son-Goku,
  Vegeta, Piccolo, Son-Gohan, Kuririn/Krillin und Freezer mit eigenen Stimmen aus Proben der
  deutschen Synchro (Zuordnung in `profile/stimmen.json`, nicht im YAML). Wie sie entstanden:
  § „Stimmproben automatisch aus Folgen der Synchro“.

## Engines im Vergleich

Gemessen am 13.12.2026, 18:01, auf crackdesk (Ryzen 9 7950X3D, WSL2), mit denselben vier
Dialogtexten aus `testdaten/faelle.yaml` und nach einem Aufwärmsatz. Die Zeiten zählen ab
dem fertigen Text (`docs/messungen.md` § „Stimmen im Vergleich“).

| Engine | läuft auf | erster Ton | Satz fertig (5–7 s Audio) | Faktor | Stimme klonen |
|---|---|---|---|---|---|
| Piper `de_DE-thorsten-high` | CPU | 0,17–0,49 s | 0,43–0,62 s | 0,07–0,09 | nein, feste Stimmen |
| Kokoro-Deutsch (Thorsten-Voice, Epoche 5) | CPU | 0,55–0,81 s | 0,55–0,81 s | 0,11–0,13 | nein |
| **Pocket-TTS `german` int8** | CPU | **0,05–0,06 s** | 0,79–1,11 s | 0,17–0,18 | ja, aus einem Take |
| Pocket-TTS `german_24l` | CPU | 0,34–0,40 s | 4,9–6,6 s | 0,95–0,99 | ja |
| OmniVoice | GPU | 0,90–1,12 s | wie erster Ton | 0,16–0,24 | ja |
| Fish S2-Pro | GPU | 2,2–3,0 s | wie erster Ton | 0,43–0,44 | ja, am besten |

Was dazugehört:

- **Streaming:** Nur Pocket streamt wirklich. Piper und Kokoro liefern Satz für Satz,
  OmniVoice und Fish erst den ganzen Text.
- **`german_24l`** ist auf der CPU fast so langsam wie Echtzeit und würde unter Last stocken.
- **Verständlichkeit:** Whisper large-v3-turbo las alle sechs mit 1–2 Fehlern auf
  77 Wörter (Wortfehlerrate 0,013–0,026), meist „Haha“ als „ha“. Alle sieben Umlautwörter
  kamen bei allen an.
- **Hörtest des Menschen (13.12.2026):** Pocket, OmniVoice und Fish klangen für ihn kaum
  verschieden. Deshalb entschied das Tempo.
- **Ähnlichkeit beim Klonen** ist hier nicht gemessen, sondern stammt aus Jarvis
  (`D:\repos\jarvis\experiments\pocket_tts\README.md`, Urteil des Menschen 29.10.2026):
  - Pocket: „kaum ähnlich“. Die Klone sind verständlich, treffen aber nicht die Person.
  - OmniVoice: knapp unter Fish, braucht etwa 2 GB VRAM.
  - Fish: am ähnlichsten, braucht 20–26 GB VRAM.
- **Speicher:** Pocket braucht keine GPU und rechnet auf einem Kern. Vier Stimmen laden im
  Container in 6,9 s (13.12.2026, 20:04, `docs/messungen.md` § „Name lesen und
  Grundstimmen“).

Was nach der Engine bis zum Ton am TV dazukommt (13.12.2026, 18:23, § „Tonweg in den TV“):

| Posten | Zeit |
|---|---|
| Tonweg über den stehenden SSH-Kanal bis zum Wiedergabestart auf `ptts` | 0,09–0,12 s |
| Stille am Anfang jeder Pocket-Ausgabe | 0,27–0,47 s, seit #11 abgeschnitten (`vorleser/stimme.py`) |
| Abbruch einer laufenden Ansage, bis es still ist | etwa 0,05 s |

Fish wäre am TV bei **2,2–3,1 s** bis zum ersten Ton (gerechnet, nicht gemessen).

## Wann ein Wechsel lohnt

Eine neue Engine ersetzt Pocket nur, wenn sie in allen drei Punkten mindestens gleichauf
liegt. Der Maßstab kommt aus Jarvis (TheVault `Patterns/Voice-Audio-Pipeline.md`, Punkt 10):

1. **Antwortzeit:** erster Ton am TV. Heute vergehen vom Einblenden der Box bis zum ersten
   Wort 1–2 s (README, 13.12.2026). Was das verdoppelt, fällt auf.
2. **Ressourcen:** Eine GPU-Engine darf nur laufen, wenn das GPU-Tor offen ist
   (`D:\ai\CrackAgent\gpu-tor.ps1`). Sie braucht also Pocket als Rückfall, wie in Szenario C
   von `docs/02-tradeoffs.md`.
3. **Klang im Blindvergleich nach Gehör**, mit denselben Texten. Das Urteil fällt der Mensch.

Am ehesten lohnt ein Wechsel für **erkennbare Figurenstimmen** (Issue #19). Pocket trifft
dort nur Stimmfarbe und Tonlage. OmniVoice oder Fish kämen näher heran, kosten aber
0,9–3 s und die GPU.

## Was eine neue Engine liefern muss

Der Dienst bekommt die Stimme über `stimme_fabrik` (`vorleser/__main__.py`). Das Objekt
braucht:

| Teil | Was |
|---|---|
| `rate: int` | Abtastrate der Ausgabe, etwa 24000 |
| `namen: list[str]` | die Stimmen, die es kennt; die Oberfläche zeigt sie |
| `sprich(text, stimme=None) -> Iterator[bytes]` | PCM s16le mono in Stücken. Das erste Stück so früh wie möglich, denn danach richtet sich der erste Ton. Eine unbekannte Stimme fällt auf die Standardstimme zurück. |
| `sprechtext(text) -> str` | nur wenn die Engine Text umschreiben muss. Pocket spricht Ziffern falsch und bricht an „...“ mitten im Satz ab (`vorleser/sprechtext.py`, gemessen am 20.12.2026). Das Protokoll hält die Umschrift fest. |

Alles Weitere erledigt `Sprecher` in `vorleser/ablauf.py`: Ansage zum TV schicken, abbrechen,
wenn die Box weg ist, die nächste Box vorziehen. In Tests ersetzt `StimmeAttrappe`
(`tests/conftest.py`) die Engine.

Messen mit denselben Werkzeugen wie am 13.12.2026:
- `experimente/stimmen_vergleich.py`: erster Ton und fertiger Satz je Engine. Mit
  `--protokoll <Tag> --suche <Ausdruck>` spricht jede Engine Sätze, die im Spiel wirklich
  vorkamen (§ „Protokoll“).
- `experimente/stimmen_pruefen.py`: Whisper liest die Hörproben zurück.
- `experimente/stimmproben_aus_folgen.py`: Stimmproben von Figuren aus Folgen ziehen und prüfen
  (§ „Stimmproben automatisch aus Folgen der Synchro“).
- `experimente/tonweg_messen.py`: Tonweg in den TV, nur nach Bescheid im Chat.

## Sprachproben: was Pocket braucht

Pocket setzt die Probe fort. Wie gut eine Stimme wird, entscheidet deshalb die Probe.

- **Ein durchgehender Take, nicht zusammengeschnitten.** In Jarvis ergaben gestückelte
  Proben aus 6–9 Takes Kauderwelsch und Wiederholungen (Wortfehlerrate bis 1,0). Ein
  einzelner Take von 4–6 s ergab bei denselben Sätzen 0 Fehler.
- **5–15 s lang**, ideal etwa 10 s.
  - Pocket nimmt höchstens die ersten 30 s.
  - Längere Proben machen das Einlesen langsamer, die Stimme aber nicht besser. Der Zustand
    der Stimme wird einmal beim Start berechnet, in Jarvis 4–8 s je Stimme auf einem Kern.
  - Die Grundstimmen hier sind 4,9 s (`mann`) und 8,7 s lang.
- **Nur eine Stimme**, ohne Musik, Geräusche oder Hall. Spielmusik unter der Probe klont
  Pocket mit.
- **Ganze Wörter am Ende.** Stille am Ende schneidet Pocket selbst ab und hängt 80 ms Pause
  an (`end_on_pause` in Pocket). Mitten im Wort abgeschnitten setzt es dieses Wort fort.
- **Die Sprechweise geht mit.** Eine ruhige Erzählstimme ergibt ruhige Ansagen, ein
  Kampfschrei ergibt Geschrei.
- **Deutsch, wenn möglich.** Eine englische oder japanische Probe bringt vermutlich ihren
  Akzent mit; gemessen ist das nicht.
- **Datei:** In der Web-Oberfläche geht alles, was der Browser abspielen kann (MP3, M4A,
  WAV, die meisten Videos). Der Browser schneidet den Ausschnitt und schickt WAV 24 kHz mono
  16 bit, auf einheitliche Lautstärke gebracht. Pocket selbst liest nur WAV mit 16 bit; für
  MP3 bräuchte es `soundfile`, das im Container fehlt.
- **Erwartung:** Pocket trifft Stimmfarbe und Tonlage, nicht die Person.
- **Private Proben** (Issue #19) kommen nie ins Repo.

## Eigene Stimmen in der Web-Oberfläche

Abschnitt „Stimmen“ der Seite (Issue #33):

1. Oben das Spiel wählen. Die Tabelle zeigt alle Figuren, die schon vorgelesen wurden (die
   häufigsten zuerst), dazu die aus dem Profil.
2. Je Figur eine Stimme wählen. „automatisch“ nimmt, was im Profil steht: die Figur, ein
   Muster oder die Standardstimme. ▶ spielt den Probesatz im Browser, der TV bleibt still.
3. Eine eigene Stimme hochladen: Datei wählen, mit „ab“ und „bis“ ein Stück wählen, in dem nur
   diese Stimme spricht, „Ausschnitt anhören“, dann „Hochladen“. Pocket liest sie sofort ein,
   ohne Neustart. Eine Grundstimme lässt sich nicht überschreiben.
4. Löschen (✕) nimmt die Stimme auch aus allen Zuordnungen; dort gilt dann wieder das Profil.

Wo was liegt, alles gitignored:

| Datei | Inhalt |
|---|---|
| `eigene-stimmen/<name>.wav` | die hochgeladenen Proben, WAV 24 kHz mono 16 bit |
| `profile/stimmen.json` | Zuordnung aus der Oberfläche je Profil: Figuren und Standardstimme. Sie liegt über dem YAML; die Kommentare im Profil bleiben unberührt. |
| `profile/figuren.json` | jeder gelesene Name je Profil mit Anzahl und Zeitpunkt. Kleine Lesefehler zählen zur selben Figur. |

Gemessen am 15.12.2026 am Container:
- Eine Probe von 6,5 s hochladen und von Pocket einlesen lassen dauerte 1,1 s.
- Eine Browser-Probe von 1,6 s Ton dauerte 0,35 s.
- Whisper large-v3-turbo las einen Satz mit der hochgeladenen Stimme wortgenau zurück. Nur
  „Capsule Corporation“ wurde zu „Capsule-Korporation“.

## Stimmproben automatisch aus Folgen der Synchro (#19)

Statt Proben von Hand aufzunehmen, zieht `experimente/stimmproben_aus_folgen.py` sie aus
Folgen mit deutscher Tonspur. Der Mensch hat am 21.12.2026 die deutsche Anime-Synchro als
Quelle gewählt. Die Proben bleiben lokal, in einem Arbeitsordner außerhalb des Repos.

1. **Ton holen:** Je Folge die deutsche Tonspur (`-map 0:a:m:language:ger`) und die deutschen
   Untertitel mit ffmpeg herausziehen.
2. **Musik weg:** `dialogue-extract` (UVR-RoFormer, aus `tools/audio-tools`) trennt Dialog und
   Restspur. Die Restspur zeigt, wie viel Musik unter einer Stelle lag.
3. **Text:** Whisper über LiteLLM, Pool `whisper`, mit Wortzeiten. Ist das GPU-Tor zu, nimmt
   das Skript die Untertitel. Die Synchro liegt auf den Lippen, die Zeiten passen darum
   ungefähr. Der Text ist aber die Übersetzung des Originals, nicht der Wortlaut der Synchro.
   Für die Zuordnung der Figuren reicht er.
4. **Sprecher:** je Äußerung ein TitaNet-Embedding (WSL, Jarvis-venv, CPU), dann Clustern über
   alle Folgen (Cosinus, Abstand 0,6). Je Cluster zeigt `cluster` Beispielsätze, Tonlage und
   die Namen, mit denen Nachbarzeilen ihn anreden. Welcher Cluster welche Figur ist,
   entscheidet ein Agent oder der Mensch beim Lesen dieser Sätze.
5. **Schneiden:** `schneiden goku=4 vegeta=0 …` sucht je Figur durchgehende Läufe eigener
   Äußerungen ohne fremde dazwischen, 8–15 s lang. Es bewertet die Musik darunter, Schreien
   (Pegel und Tonlage über dem Üblichen der Figur) und wie nah jede Äußerung an der Mitte der
   Figur liegt. Die Ränder legt es in die nächste Stille, damit Wortenden dranbleiben. Die
   Datei ist WAV 24 kHz mono 16 bit auf −20 dBFS RMS, Spitze höchstens 0,9, wie beim Upload.
6. **Prüfen:** `pruefen` hält jede Probe in 1,5-s-Fenstern gegen alle Sprecher-Mitten. Das geht
   auch mit einem Satz, den Pocket mit der geklonten Stimme spricht.
7. **Einbauen:** über die Web-Oberfläche oder ihre Schnittstelle (`POST /api/stimmen/<name>`,
   dann `POST /api/zuordnung/<profil>`), ohne Neustart.

Was am 21.12.2026 herauskam, steht in `docs/messungen.md`. Kurz: Sechs Figuren aus sechs Folgen,
jede Probe in allen Fenstern ihrer Figur. Mit der Probe sprach Pocket den Testsatz so
verständlich wie mit `mann` oder besser. Pocket würfelt allerdings: Derselbe Satz mit derselben
Stimme bricht mal ab und kommt mal ganz.

## Protokoll: Ansagen nachhören und nachspielen

Seit dem 20.12.2026 (#42) liegt jede Ansage in `protokoll/<Tag>/`: der Screenshot (`.jpg`), der
Ton, so wie er zum TV ging (`.wav`), und eine Zeile in `ansagen.jsonl` mit Zeit, Spiel, Bereich,
Figur, Stimme und Text. Nur lokal, gitignored.

In der Web-Oberfläche, Abschnitt „Protokoll“, je Ansage:

| Knopf | Was |
|---|---|
| ▶ Gehört | der Ton von damals. Klingt er falsch, obwohl der Text stimmt, lag es an der Stimme. |
| ▶ Neu sprechen | derselbe Text mit der oben gewählten Stimme |
| Neu lesen | das Bild mit dem heutigen Profil. „Angezeigte neu lesen“ prüft alle auf einmal, etwa nach einer Änderung am Profil. |
| In Galerie | Bild als Testfall behalten: „Box“ = richtig vorgelesen, „keine Box“ = hätte still bleiben sollen |

Alles davon spielt im Browser, der Fernseher bleibt still.

Für mehr als eine Ansage auf einmal, in WSL:

```bash
# Versprecher suchen: Whisper liest den Ton zurück, die auffälligsten Ansagen stehen oben
~/.venvs/jarvis/bin/python experimente/protokoll_pruefen.py --tag 2026-12-20

# andere Engines mit Sätzen aus dem Spiel, hier alle mit drei Punkten
~/.venvs/spiel-vorleser-tts/bin/python experimente/stimmen_vergleich.py \
    --protokoll 2026-12-20 --suche '\.\.\.' --nur piper kokoro pocket_klein_int8
```

OmniVoice und Fish brauchen die GPU: vorher das Tor fragen (`D:\ai\CrackAgent\gpu-tor.ps1`).

Aufbewahrung in `.env`: `VORLESER_PROTOKOLL_TAGE` (7; 0 schaltet das Protokoll ab) und
`VORLESER_PROTOKOLL_MB` (2000; darüber gehen die ältesten Tage zuerst, der heutige nie).

## Fertige Stimmen von Kyutai

Pocket 4.0.1 bringt 27 vorberechnete Stimmen mit, für jede Sprache als `.safetensors`. Das
deutsche Set liegt im Hugging-Face-Repo `kyutai/pocket-tts-without-voice-cloning` unter
`languages/german/embeddings/` (gelesen 15.12.2026): 27 Dateien, zusammen 157 MB, je
3,5–7,3 MB. Eine davon ist `juergen`, ein deutscher Sprecher. Die übrigen stammen aus
englischen und anderen Datensätzen.

Weder heruntergeladen noch gehört. Pocket lädt eine solche Datei in 0,01–0,09 s statt
4–8 s für eine WAV-Probe (Jarvis, 29.10.2026).
