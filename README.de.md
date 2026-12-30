# VoiceMyGame (Spiel-Vorleser)

[English](README.md) · Deutsch

Liest Kindern die Dialogboxen von Switch-Spielen vor, die nicht voll vertont sind. Der
gerootete LG-Fernseher liefert das Bild, crackdesk erkennt den Text und spricht ihn, der
Fernseher spielt die Ansage ab. Unabhängig vom Spiel, ohne Mods, ähnlich dem WoW-Addon
„Spoken".

## Stand

**Erste Version** (seit 13.12.2026, Milestone „B: Erste Version“). Die Spec ist
abgeschlossen (Reihenfolge nach `TheVault/Patterns/Spec-Driven-Kickoff.md`):

| Phase | Dokument |
|---|---|
| 0–1 Idee und Anforderungen | [docs/01-anforderungen.md](docs/01-anforderungen.md) |
| 2 Szenarien, der Mensch wählt | [docs/02-tradeoffs.md](docs/02-tradeoffs.md) |
| 3 Spec-Lock: Architektur | [docs/04-architektur.md](docs/04-architektur.md) |
| Spielprofil-Format | [docs/03-spielprofil.md](docs/03-spielprofil.md) |
| Stimmen: Engines, Wechsel, Sprachproben | [docs/05-stimmen.md](docs/05-stimmen.md) |
| Messwerte mit Datum | [docs/messungen.md](docs/messungen.md) |

## Starten

Aus **WSL**, denn dort liegen der SSH-Schlüssel für den TV und der HF-Cache mit
Pocket-TTS:

```bash
cd /mnt/d/ai/spiel-vorleser
cp .env.example .env                      # einmalig: SSH-Ziel des TVs eintragen
docker compose up -d --build              # Web-Oberfläche: http://<crackdesk>:8770/
VORLESER_TON=aus docker compose up -d     # ohne Ton am TV, etwa zum Einrichten
docker compose logs -f
docker compose stop                       # nach dem Spielen wieder aus
```

Der Container läuft nur bei Bedarf und startet nicht mit Docker oder Windows mit (seit 29.12.2026).

Nach dem Start ist das Vorlesen **aus**. In der Web-Oberfläche:
1. Spiel antippen, damit das Vorlesen einschaltet.
2. „Aus“ schaltet es wieder ab.
3. Hat ein Spiel mehrere Bereiche, etwa Zelda mit Dialog und Antworten oder Pokémon mit
   Gesprächen, Meldungen und Kampftext, lässt sich jeder per Haken unter den Spielknöpfen
   einzeln abschalten.

Darunter steuert man die Stimme (seit 24.12.2026): Pause mitten im Satz, „Nochmal vorlesen“, Tempo,
Lautstärke und ob der Ton am Fernseher oder auf dem Gerät mit der Web-Seite kommt (Kopfhörer). Spricht
eine Figur mit der falschen Stimme, lässt sie sich direkt an der letzten Ansage ändern.

Gelesen wird nur, solange vorne ein HDMI-Eingang läuft. Der Code ist in den Container
eingehängt: Läuft der Container gerade, genügt nach einer Änderung `docker compose restart`, am besten sofort nach dem
`git pull`: Die Web-Seite kommt schon aus dem neuen Stand und sagt bis dahin, dass der Neustart fehlt. Ändert sich
`docker-compose.yml` (zuletzt die Frist zum Beenden, 30.12.2026), braucht es `docker compose up -d`.

Reißt der TV-Kanal ab, steht der Grund in `protokoll/tv.log` (rotierend, 1 MB × 5, gitignored)
und im Container-Log: jede Zeile, die ssh oder der Helfer auf stderr schreiben (`TV-Helfer: …`),
dann `TV-Kanal beendet (ssh rc=…)`. `rc=255` heißt, ssh selbst hat aufgegeben (Netz,
Zeitüberschreitung); jeder andere Wert kommt vom Helfer, der dann vorher sagt, warum er endete. Der Dienst verbindet von selbst neu und liest die
Box noch einmal, falls sie noch steht; die Web-Oberfläche zeigt so lange einen Hinweis.

## Ein neues Spiel einrichten

In der Web-Oberfläche unter „Profil einrichten“ (Einzelheiten: `docs/03-spielprofil.md`):
1. Screenshot holen, während eine Dialogbox steht, Textbereich und Merkmal aufziehen.
2. Ist die Box halb durchsichtig, zwei „Kanten“ an Ober- und Unterrand statt eines Farbmerkmals.
3. Ein paar Bilder mit „In Galerie: Box“ bzw. „keine Box“ ablegen, vor allem Menüs.
4. „Galerie prüfen“. Liest das Profil ein Menü als Box, einen Ausschluss auf etwas ziehen, das
   nur das Menü hat.
5. Tippt das Spiel den Text Buchstabe für Buchstabe, den Schalter „Text wird getippt“ setzen.
6. Speichern. Profil und Galerie (`testdaten/<profil>/`) danach committen: Die Galerie ist
   zugleich Testfall.
7. Unter „Stimmen“ je Figur eine Stimme wählen oder eine eigene Sprachprobe hochladen
   (`docs/05-stimmen.md`). Die Zuordnung und eigene Proben bleiben lokal und kommen nicht ins
   Repo.

## Prüfen

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-test.txt
.venv\Scripts\python.exe -m pytest -q tests
```

Die Tests nehmen Attrappen für TV und Stimme, es kommt kein Ton am TV. Der Test mit der
echten Texterkennung lädt PP-OCRv6 beim ersten Lauf herunter. Der Durchlauf über den
Mitschnitt läuft nur, wenn `aufnahmen/20261213-163154/` lokal vorhanden ist.

## Wenn etwas falsch vorgelesen wurde

In der Web-Oberfläche unter „Protokoll“ steht jede Ansage der letzten 7 Tage mit Screenshot, Text
und Ton (#42). „▶ Gehört“ spielt ab, was am TV zu hören war, „▶ Neu sprechen“ dasselbe mit einer
anderen Stimme, „Neu lesen“ erkennt den Text mit dem heutigen Profil noch einmal. Alles spielt im
Browser, der TV bleibt still. Mehr, auch der Vergleich mit anderen Engines: `docs/05-stimmen.md`
§ „Protokoll“.

## Wenn eine Box stumm bleibt

Steht die Box am TV, wird aber nicht vorgelesen, zuerst „Warum liest er nicht?“ in der
Web-Oberfläche. Es nennt den Grund und legt das Bild in den Editor. Genauer, mit Vorschlag für ein
neues Rechteck:

```powershell
.venv\Scripts\python.exe -m vorleser.diagnose
```

- Das Werkzeug holt einen Screenshot über den laufenden Dienst und gleicht ihn mit dem Profil
  ab (`--profil <id>`, Standard `dragonball`). Mit `--bild <datei>` prüft es ein vorhandenes Bild.
- Je Merkmal zeigt es den gefundenen Anteil der Farbe bzw. der Kante. Fällt ein Farbmerkmal
  durch, sucht es die Farbe 30 px darüber und darunter und schlägt ein Rechteck vor, das alte
  und neue Lage abdeckt. Ausschluss-Merkmale stehen als solche da.
- Dazu erkennt es den Text und speichert Rohbild und markiertes Bild unter `ausgabe/diagnose/`.
- Am Ende steht ein fertiger Eintrag für `testdaten/faelle.yaml`.
- Der Screenshot ist am TV unsichtbar, vorgelesen wird nichts.
- Exit-Code: 0 = Box erkannt, 1 = nicht erkannt, 2 = kein Bild.

Offene Arbeit steht in den GitHub-Issues, die Phasen sind Milestones.

## Inhalt

| Pfad | Was |
|---|---|
| `testdaten/` | Screenshots vom TV plus `faelle.yaml`: was je Bild vorgelesen werden soll. Dazu je Spiel die Galerie aus der Web-Oberfläche, `testdaten/<profil>/galerie.yaml`. Die Spielbilder gehören ihren Verlagen und liegen nur als Testdaten und zur Illustration hier (wie in der englischen README; bis 26.12.2026 stand hier „nur für private Tests“, das Repo ist seit 14.12.2026 öffentlich). |
| `profile/` | Spielprofile: wo ein Spiel Dialogtext zeigt und woran man die Box erkennt. Format in `docs/03-spielprofil.md` |
| `vorleser/` | der Dienst: TV-Kanal und TV-Helfer, Schleife, Texterkennung, Stimme, Web-Oberfläche; `diagnose.py` gleicht ein Bild mit dem Profil ab |
| `protokoll/` | Screenshot, Text und Ton jeder Ansage, 7 Tage und höchstens 2 GB (`.env`). Nur lokal, gitignored |
| `tests/` | pytest mit Attrappen für TV und Stimme |
| `stimmen/` | Stimmvorlagen für Pocket-TTS, je Datei eine Stimme. `mann.wav` ist mit Piper `de_DE-thorsten-high` gerendert (Thorsten-Voice, CC0). `frau`, `kind` und `alt` sind mit OmniVoice entworfen (`experimente/stimmen_entwerfen.py`). Welche Figur welche Stimme bekommt, steht im Profil |
| `experimente/` | Spikes der Spec-Phase; `spielprobe.py` startet die App mit gezeichneten Dialogbildern, ohne TV, Modelle und Ton, zum Durchspielen |
| `docs/` | Spec und Messungen |

## Bausteine aus Nachbarprojekten

- **Bild und Ton am TV:** `D:\repos\lg-c2-webos` (Root, Capture-Dienst, Sprachausgang
  `ptts`, SSH-Zugang).
- **Stimmen:** Jarvis, `D:\repos\jarvis` (Fish Speech, Stimmen je Sektion in
  `configs/voices.yaml`, Messungen zu Pocket-TTS).
- **OCR-Erfahrung:** `D:\repos\LAN\film` (RapidOCR für den CS2-Killfeed).

## Labels

| Label | Heißt |
|---|---|
| `cloud` | reine Agentenarbeit ohne GPU und lokale Dateien |
| `lokal` | braucht crackdesk, den TV oder Dateien außerhalb des Repos |
| `mensch` | braucht Urteil oder Hände des Menschen (etwa: Switch spielen) |
| `nach-poc` | ruht |
| `in-arbeit` | belegt per `claim.ps1` |
| `wartet:mensch` / `wartet:gpu` / `wartet:agent` | Wartegrund |
