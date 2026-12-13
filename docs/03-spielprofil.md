# Spielprofil

Ein Spielprofil sagt dem Vorleser, **wo** ein Spiel seinen Dialogtext zeigt und **woran** man
erkennt, dass gerade wirklich eine Dialogbox steht. Die Web-Oberfläche legt Profile an
(Anforderung Muss 9 in `01-anforderungen.md`), der Vorleser liest sie. Ein Profil ist eine
YAML-Datei unter `profile/`, eine je Spiel.

Erstes Profil: [`profile/dragonball.yaml`](../profile/dragonball.yaml), vermessen und geprüft
am 13.12.2026 (`messungen.md` § Spielprofil Dragon Ball).

## Format

Alle Koordinaten in Pixeln auf dem Screenshot des TV, Rechtecke als `[x, y, breite, höhe]`.

```yaml
name: Dragon Ball              # Anzeige in der Web-Oberfläche
aufloesung: [1920, 1080]       # Screenshot-Größe, auf die sich die Rechtecke beziehen
bereiche:
  - name: Dialogbox
    text: [410, 830, 1090, 135]          # hier wird gelesen; hier sucht der Pixelvergleich Änderungen
    merkmale:                            # alle müssen passen, sonst ist die Box nicht da
      - name: Rahmen unten
        rechteck: [600, 985, 800, 4]
        farbe: [183, 98, 48]             # RGB, aus dem Screenshot übernommen
        toleranz: 40                     # Farbabstand (euklidisch, RGB), bis zu dem ein Pixel zählt
        mindestanteil: 0.5               # so viel des Rechtecks muss die Farbe haben
    sprecher: [390, 750, 610, 65]        # optional; wird nie vorgelesen, wählt aber die Stimme
stimmen:                                 # optional (Issue #18); fehlt es, spricht die Standardstimme des Dienstes
  standard: mann                         # Boxen ohne Namen und unbekannte Figuren
  figuren:                               # Name wie im Spiel -> Stimme; kleine Lesefehler sind egal
    Bulma: frau
    Son-Gohan: kind
    Muten-Roshi: alt
  muster:                                # Regex auf den Namen, der Reihe nach; für Namenlose
    "frau|mädchen|erin$": frau           #   wie „Frau mit Angst vor …“
    "\\balt|opa": alt                     #   wie „Freundlicher alter Mann“
```

| Feld | Pflicht | Bedeutung |
|---|---|---|
| `text` | ja | Nur die Textzeilen. Der Namensreiter liegt außerhalb, so landet der Name nie im Vorlesetext. |
| `merkmale` | ja, mindestens eins | Etwas Deckendes, das nur bei echter Box an fester Stelle steht, etwa eine Rahmenlinie. Ein Farbmerkmal kostet unter 1 ms je Bild. |
| `sprecher` | nein | Ort des Namens. Er wird nie vorgelesen, aber mitgelesen (30–60 ms) und wählt die Stimme. Der Verlauf zeigt ihn. |
| `stimmen` | nein | Stimme je Figur. Eine Stimme ist eine Datei `stimmen/<name>.wav`: `mann`, `frau`, `kind`, `alt`. Gesucht wird erst die Figur, ähnlich geschrieben reicht (85 %). Danach kommt das erste passende Muster, sonst `standard`. Die Web-Oberfläche bearbeitet `stimmen` nicht, behält es aber beim Speichern. |
| `stabil_bilder` | nein, Standard 1 | So viele Screenshots hintereinander muss der Textbereich gleich aussehen, bevor gelesen wird. 2 für Spiele, die Text Buchstabe für Buchstabe tippen (Muss 4). Kostet je Bild 1 s. |

Mehrere `bereiche` sind erlaubt, etwa für ein Spiel mit Dialogbox und eigener Hinweisbox.

## Warum Merkmale nötig sind

- Ein Rechteck allein reicht nicht. In Dragon Ball erscheinen Sprechblasen und Untertitel
  teils mitten im Textbereich der Dialogbox (`blase_hoelle`, `zwei_blasen`,
  `untertitel_weg`).
- Die orange Rahmenlinie dagegen gibt es nur bei der Box. Sie fehlt auch, solange die Box
  halb ein- oder ausgeblendet ist. Damit liest der Vorleser nie eine halb transparente Box
  (Fall `box_blendet_ein`).

## So entsteht ein Profil in der Web-Oberfläche

1. „Screenshot holen“ zeigt das aktuelle Bild vom TV, während eine Dialogbox steht.
2. Den Textbereich aufziehen, ohne den Namen.
3. Ein Merkmal aufziehen, einen schmalen Streifen über etwas Deckendem wie dem Rahmen.
   - Den Streifen ein paar Pixel über und unter die Linie ziehen. Dragon Ball verschiebt
     die Box je nach Szene um bis zu 9 px (`messungen.md` § 19:47).
   - Den Mindestanteil so setzen, dass die Linie allein ihn sicher erreicht, etwa
     Liniendicke durch Streifenhöhe mal 0,6.
   - Die Oberfläche übernimmt die mittlere Farbe des Streifens.
   - Sie schlägt Toleranz und Mindestanteil vor.
4. Prüfen:
   - „Text erkennen“ zeigt, was im Textbereich gelesen wird.
   - „Probe vorlesen“ spricht es am TV.
   - Das Merkmal muss auf einem zweiten Screenshot ohne Box durchfallen.
5. Speichern. Ein Tipp auf das Profil schaltet das Vorlesen damit ein.

**Wenn später eine Box stumm bleibt:** `python -m vorleser.diagnose` (README § „Wenn eine Box
stumm bleibt“). Es zeigt, welches Merkmal durchfällt und wo die Farbe stattdessen liegt, und
schlägt ein neues Rechteck vor. Danach das Bild als Testfall aufnehmen.

Die Web-Oberfläche bearbeitet den **ersten** Bereich eines Profils. Beim Speichern bleibt der
Kommentarblock am Dateianfang erhalten, Kommentare weiter unten gehen verloren (Git hat sie
noch).
