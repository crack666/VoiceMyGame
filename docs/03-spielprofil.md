# Spielprofil

Ein Spielprofil sagt dem Vorleser, **wo** ein Spiel seinen Dialogtext zeigt und **woran** man
erkennt, dass gerade wirklich eine Dialogbox steht. Die Web-Oberfläche legt Profile an
(Anforderung Muss 9 in `01-anforderungen.md`), der Vorleser liest sie. Ein Profil ist eine
YAML-Datei unter `profile/`, eine je Spiel.

Erstes Profil: [`profile/dragonball.yaml`](../profile/dragonball.yaml), vermessen und geprüft
am 13.12.2026 (`messungen.md` § Spielprofil Dragon Ball). Zweites:
[`profile/zelda-totk.yaml`](../profile/zelda-totk.yaml) mit halb durchsichtiger Box, Kanten und
Ausschluss (`messungen.md` § Zelda, Issue #22).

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
| `merkmale` | ja, mindestens eins ohne `ausschluss` | Etwas, das nur bei echter Box an fester Stelle steht, etwa eine Rahmenlinie. Ein Merkmal kostet unter 1 ms je Bild. Arten und Ausschluss: § „Merkmal-Arten“. |
| `sprecher` | nein | Ort des Namens. Er wird nie vorgelesen, aber mitgelesen (30–60 ms) und wählt die Stimme. Der Verlauf zeigt ihn. |
| `sprecher_im_text` | nein, Standard aus | Der Name steht vorn im Text selbst, mit Doppelpunkt („Lukas: Hey …“, Pokémon, #35). Als Name gelten höchstens drei großgeschriebene Wörter vor dem Doppelpunkt („Prof. Eich“). Er wird vor dem Vergleich abgetrennt, nie vorgelesen, aber wie `sprecher` für die Stimme genommen und im Verlauf gezeigt. Statt `sprecher`, nicht zusätzlich: Ein fester Ausschnitt läse bei Zeilen ohne Namen deren Anfang („Klasse!“). In der Web-Oberfläche der Schalter „Der Name steht vorn im Text“. |
| `stimmen` | nein | Stimme je Figur. Eine Stimme ist eine Datei `stimmen/<name>.wav`: `mann`, `frau`, `kind`, `alt`. Gesucht wird erst die Figur, ähnlich geschrieben reicht (85 %). Danach kommt das erste passende Muster, sonst `standard`. In der Web-Oberfläche (Abschnitt „Stimmen“, #33) lassen sich Figuren und Standardstimme überschreiben. Das landet in `profile/stimmen.json`, nicht im YAML, und gewinnt gegen das YAML. Beim Speichern des Profils bleibt `stimmen` im YAML erhalten. |
| `stabil_bilder` | nein, Standard 1 | So viele Screenshots hintereinander muss der Textbereich gleich aussehen, bevor gelesen wird. 2 für Spiele, die Text Buchstabe für Buchstabe tippen (Muss 4), etwa Zelda: Dann kommt nur der fertige Text, etwa 1 s später. In der Web-Oberfläche der Schalter „Text wird getippt“. |
| `schrift_ab` | nein, Standard aus | Nur für helle Schrift auf halb durchsichtigem Kasten (Ocarina, #40). Beim Vergleich „gleich oder neu?“ zählen dann nur Pixel, deren hellster Farbkanal mindestens diesen Wert hat, also die Schrift, auch farbige Wörter. Ohne das Feld gilt der Text bei jeder Kamerafahrt als neu: `stabil_bilder` wartet dann auf ein ruhiges Bild, und die Texterkennung läuft jedes Mal. Der Wert liegt zwischen dem Hintergrund im Kasten und der Schrift (Ocarina: 160, stabil von 150 bis 185). Nur im YAML, nicht in der Web-Oberfläche. |

Mehrere `bereiche` sind erlaubt, etwa für ein Spiel mit Dialogbox und eigener Hinweisbox. Jeder lässt sich einzeln abschalten (§ „Antwortliste“, letzter Punkt). Darum lohnt es, Text, der nicht vorgelesen werden soll, in einen eigenen Bereich zu legen, auch wenn er in derselben Box steht: Pokémon trennt Gespräche und Meldungen („Ein wildes Rattfratz erscheint!“) am lila Rand der Meldungen, ein Ausschluss-Merkmal im einen Bereich, ein Pflicht-Merkmal im anderen (#35).

## Antwortliste: nur der gewählte Eintrag

Ein Bereich mit `auswahl:` liest nicht sein ganzes Textrechteck, sondern nur den Eintrag, der
gerade gewählt ist, und jedes Mal neu, wenn der Pfeil wandert (Issue #25). Zelda rahmt den
gewählten Eintrag mit einer dünnen hellen Linie, die anderen nicht.

```yaml
- name: Antworten
  text: [1475, 600, 315, 420]     # x-Spanne der Einträge; y und Höhe = Suchbereich
  merkmale: []                    # nur Ausschlüsse nötig, die Auswahl erkennt sich am Rahmen
  auswahl:
    spalte: [1700, 600, 80, 420]  # Streifen über den Rahmen, ohne Text darin
    hoehe: 64                     # Abstand Ober- zu Unterrand des gewählten Eintrags
    hell: 140                     # Standard: Mindesthelligkeit einer Rahmenzeile (Median im Streifen)
    innen: 90                     # Standard: so hell darf es innen direkt am Rahmen höchstens sein
    spiel: 4                      # Standard: erlaubte Abweichung von hoehe
```

- Gesucht werden zwei helle Zeilen im Abstand `hoehe`, innen daneben dunkel. Gelesen wird
  dazwischen, in der x-Spanne von `text`.
- Eine Antwort wartet, bis die Ansage eines anderen Bereichs zu Ende ist und keine andere Box
  mehr auf `stabil_bilder` wartet. So kommt erst die Frage, dann die Antwort.
- Ein neuer Pfeilstand bricht die vorige Antwort ab.
- Die Web-Oberfläche bearbeitet nur den ersten Bereich; `auswahl` steht von Hand im YAML und
  bleibt beim Speichern erhalten.
- **Abschalten:** Hat das aktive Profil mehr als einen Bereich, zeigt die Oberfläche unter den
  Spielknöpfen einen Haken je Bereich („Vorlesen: ☑ Dialogbox ☑ Antworten“). Das gilt sofort
  und bleibt über Neustarts, gespeichert in `profile/schalter.json` (nicht versioniert), nicht
  im Profil: Speichern über die Oberfläche würde dessen Kommentare verwerfen.

## Merkmal-Arten

| Art | Felder | Zählt | Wofür |
|---|---|---|---|
| `farbe` (Standard, `art` fehlt) | `farbe`, `toleranz` | Pixel, deren Farbe höchstens `toleranz` entfernt liegt | deckende Rahmen und Flächen (Dragon Ball) |
| `kante` | `dunkel: oben\|unten`, `faktor` | Spalten, in denen die dunkle Hälfte des Rechtecks höchstens `faktor` mal so hell ist wie die andere | halb durchsichtige Boxen, deren Farbe vom Hintergrund abhängt (Zelda) |

Beide brauchen `rechteck` und `mindestanteil`.

- **Kante:** das Rechteck quer über den Rand der Box legen, halb innen, halb außen. `dunkel`
  sagt, welche Hälfte in der Box liegt: `unten` an der Oberkante, `oben` an der Unterkante.
  Zelda dunkelt auf etwa 0,6 ab, im dunklen Modus auf 0,3; `faktor: 0.8` trägt beides.
  Spalten, deren helle Hälfte unter Helligkeit 20 liegt, zählen nie: Schwarz durch Schwarz ist
  kein Abdunkeln, sonst gälte ein Ladebildschirm als Box.
- **Ausschluss** (`ausschluss: true`, jede Art): Ist das Merkmal da, gilt die Box als *nicht*
  da. Für Menüs, die der Box ähneln, aber etwas Eigenes haben, in Zelda die beige Leiste mit
  den Knopfhinweisen.

```yaml
merkmale:
  - name: Oberkante
    rechteck: [600, 788, 720, 22]
    mindestanteil: 0.6
    art: kante
    dunkel: unten
    faktor: 0.8
  - name: Menueleiste
    rechteck: [0, 1020, 800, 50]
    farbe: [216, 216, 197]
    toleranz: 40
    mindestanteil: 0.5
    ausschluss: true
```

## Text ohne Kasten

Manche Spiele schreiben frei über das Bild, etwa die Fundtexte im Remake von *Ocarina of Time*
(#40). Dann gibt es keinen Rahmen als Merkmal. Was trotzdem trägt (`profile/zeldaocarina.yaml`):

- **Der Weiter-Pfeil** unter dem Text, deckend und immer an derselben Stelle. Erscheint er erst,
  wenn der Text fertig getippt ist, sagt er beides: Text ist da, und er ist vollständig. Dann
  genügt `stabil_bilder: 1`.
  - Wippt der Pfeil, das Rechteck so klein ziehen, dass es in jeder Lage ganz im Pfeil liegt.
- **Helle Schrift** im Textbereich als zweites Merkmal mit kleinem Anteil (eine kurze Zeile
  füllt etwa 1 %).
- **Ausschlüsse**, weil ein so kleines Rechteck zufällig passen kann, etwa auf gelbem Boden oder
  einem goldgelben Goronenbauch:
  - dieselbe Farbe direkt über oder neben dem Pfeil;
  - eine Anzeige, die bei Text nie zu sehen ist, hier die Minikarte.
- **Untertitel** vertonter Zwischensequenzen stehen oft an derselben Stelle, aber ohne Pfeil. So
  bleiben sie stumm, und der Vorleser redet nicht über die Sprecher.

Deckende Knopfhinweise wie „Gesprächs-Log (Y)“ sind ebenfalls gute Merkmale. Ein Knopf allein
reicht aber nicht: In den Menüs desselben Spiels sitzt an genau der Stelle „Zurück (B)“.

**Farben in hellen und dunklen Szenen messen.** Dasselbe Weiß lag in Ocarina zwischen (195, 196,
181) in der Höhle und (244, 246, 252) im Licht. Ein Profil aus nur einer Szene trifft die andere
nicht. Die Farbe in die Mitte legen, die Toleranz so weit wie nötig.

## Galerie: Bilder zum Schärfen

Ein Profil, das an einem einzigen Screenshot entsteht, weiß nichts über Menüs und andere
Szenen. Darum sammelt die Web-Oberfläche je Spiel eine Galerie (Issue #23):

- „In Galerie: Box“ bzw. „In Galerie: keine Box“ legt den aktuellen Screenshot ab.
- „Galerie prüfen“ ordnet alle Bilder mit dem Profil im Editor ein, auch ungespeichert, und
  rahmt falsch eingeordnete rot.
- Tippen auf ein Bild legt es auf die Leinwand; dort lässt sich an genau diesem Bild ein
  Merkmal oder Ausschluss aufziehen.

Abgelegt wird unter `testdaten/<profil-id>/`: die Bilder unverändert, dazu `galerie.yaml` mit
`bild`, `erwartet` (Name des Bereichs oder `null`; eine Liste, wenn mehrere zugleich zu sehen sind,
etwa `[Dialogbox, Antworten]`), `aufgenommen`, `notiz`. Die Knöpfe der Oberfläche kennen nur den
ersten Bereich; Listen stehen von Hand in der Datei. Die Galerie ist damit
zugleich Testfall: `tests/test_galerie.py` prüft jedes Profil gegen seine Galerie. Neue Bilder
also committen.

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
3. Ein Merkmal aufziehen, einen schmalen Streifen über etwas Deckendem wie dem Rahmen. Ist die
   Box halb durchsichtig, stattdessen zwei Kanten (§ „Merkmal-Arten“).
   - Den Streifen ein paar Pixel über und unter die Linie ziehen. Dragon Ball verschiebt
     die Box je nach Szene um bis zu 9 px (`messungen.md` § 19:47).
   - Den Mindestanteil so setzen, dass die Linie allein ihn sicher erreicht, etwa
     Liniendicke durch Streifenhöhe mal 0,6.
   - Die Oberfläche übernimmt die mittlere Farbe des Streifens.
   - Sie schlägt Toleranz und Mindestanteil vor.
4. Prüfen:
   - „Text erkennen“ zeigt, was im Textbereich gelesen wird. Schneidet der Bereich Text ab, steht das
     dabei, und „Bereich vergrößern“ behebt es.
   - „Probe vorlesen“ spricht es am TV.
   - Das Merkmal muss auf einem zweiten Screenshot ohne Box durchfallen.
5. Galerie anlegen: ein paar Bilder mit Box, dazu Menüs, Karte und offene Welt ohne Box.
   „Galerie prüfen“; liegt ein Menü daneben, einen Ausschluss auf etwas ziehen, das nur das
   Menü hat.
6. Speichern. Ein Tipp auf das Profil schaltet das Vorlesen damit ein.

**Wenn später eine Box stumm bleibt:** „Warum liest er nicht?“ in der Web-Oberfläche, genauer `python -m vorleser.diagnose` (README § „Wenn eine Box
stumm bleibt“). Es zeigt, welches Merkmal durchfällt und wo die Farbe stattdessen liegt, und
schlägt ein neues Rechteck vor. Danach das Bild als Testfall aufnehmen.

Die Web-Oberfläche bearbeitet den **ersten** Bereich eines Profils. Beim Speichern bleibt der
Kommentarblock am Dateianfang erhalten, Kommentare weiter unten gehen verloren (Git hat sie
noch).
