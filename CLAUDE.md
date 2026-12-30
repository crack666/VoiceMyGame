# spiel-vorleser — Hinweise für Agenten

- **Spec-Lock steht** (`docs/04-architektur.md`, 13.12.2026). Was davon abweicht, erst
  dort ändern, dann bauen. (Bis 13.12.2026 stand hier „Spec-Phase. Kein Anwendungscode …“.)
- Der Dienst läuft als Container (`docker compose` **aus WSL**, siehe README), seit 29.12.2026 **nur bei
  Bedarf**: aus ist der Normalzustand, nicht von dir aus starten. Der Code ist eingehängt: Eine Änderung
  gilt ab dem nächsten Start; nur wenn er gerade läuft, `docker compose restart` (das startet auch einen
  gestoppten Container). Ein Neubau ist nur bei `requirements.txt` oder `Dockerfile` nötig.
- **Tests nie gegen den echten Tonausgang:** `TvAttrappe` nehmen. Am echten TV ohne Ton
  prüfen: `VORLESER_TON=aus`.
- **Der TV ist echt.** Screenshots sind unsichtbar, aber ein Ton auf `ptts` senkt im
  Wohnzimmer den Spielton ab, während ein Kind spielt. Ansagen am TV nur nach Bescheid
  im Chat.
- `luna-send` über SSH nur mit `ssh -tt` (sonst rc 0 ohne Antwort), siehe
  `docs/messungen.md`.
- Messwerte nur mit Datum, in `docs/messungen.md`.
- **Box stumm?** Zuerst `python -m vorleser.diagnose`, nicht von Hand nachrechnen. Den
  Vorschlag gegen alle Testfälle prüfen (`pytest`), das Bild als Testfall aufnehmen.
- **Falsch vorgelesen?** Zuerst ins Protokoll (Web-Oberfläche oder `protokoll/<Tag>/`): Dort
  liegen Screenshot, gelesener Text und der Ton von damals. Stimmt der Text, lag es an der Stimme
  (`docs/05-stimmen.md` § „Protokoll“).
- **Liest ein Menü mit?** Bild in die Galerie des Spiels (`testdaten/<profil>/galerie.yaml`,
  Web-Oberfläche „In Galerie: keine Box“), dann einen Ausschluss suchen. Bei halb
  durchsichtigen Boxen Kanten statt Farbe (`docs/03-spielprofil.md` § Merkmal-Arten).
- Die Web-Oberfläche schreibt Profile und Galeriebilder ins Repo. Was der Mensch dort ablegt,
  prüfen und committen, nicht als fremd liegen lassen.
- **Bei unklaren Screenshots den Menschen fragen**, statt zu raten. Das gilt etwa, wenn
  unklar ist, welche Textart ein Bild zeigt, oder was vorgelesen werden soll. (Ansage des
  Menschen vom 13.12.2026.)
- GPU-Arbeit (Bildmodell, Fish) nur über `D:\ai\CrackAgent\gpu-tor.ps1`.
