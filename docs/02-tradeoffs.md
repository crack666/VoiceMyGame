# Phase 2: Szenarien zur Wahl

Stand 13.12.2026. **Der Mensch wählt**, danach folgt der Spec-Lock (Phase 3). Kein
Anwendungscode vor dieser Wahl.

Für alle Szenarien gleich: Bild vom LG C2 per `executeOneShot` in 1080p, Rechnen auf
crackdesk, Ausgabe über den TV-Sprachausgang `ptts`, der den Spielton absenkt. Welche
OCR-, Bild- und Sprachmodelle es am Ende werden, wird vor dem Spec-Lock aktuell
recherchiert und am Korpus gemessen (Issues A-3, A-4). Die Namen unten sind die
Kandidaten, die schon im Haus gemessen wurden.

## A — Alles auf der CPU

**Passt, weil** es nie an der GPU hängt: Das Kind kann spielen, während am PC gespielt
oder gerendert wird.

- Screenshots in 1080p, etwa 1–2 pro Sekunde, nur während der Switch-Eingang vorne ist
- Dialog finden ohne Spielwissen: Text, der neu erscheint und dann stillsteht, ist
  Dialog; was dauerhaft steht, ist Anzeige; was nur aufblitzt, ist Effekt
- OCR auf der CPU (RapidOCR mit einem Modell, das Umlaute kann)
- Stimme auf der CPU (Kandidat Pocket-TTS: erster Ton 0,06 s, Streaming)
- Ton per SSH in `ptts`

| Pro | Contra |
|---|---|
| schnell bis zum ersten Wort | Stimme schlichter, Klonen schwach (eine Erzählstimme ist dafür ok) |
| unabhängig vom GPU-Tor | Heuristik kann sich bei ungewöhnlichen Spielen irren |
| einfach zu betreiben | Sprecher nur über Lage im Bild erkennbar, nicht über Verstehen |

- **Kosten:** keine laufenden.
- **Betrieb:** ein Dienst auf crackdesk.
- **Risiken:** Umlaute (Modellfrage), Fehlgriffe der Heuristik, TV-Last.
- **Wann wählen:** wenn „funktioniert immer und sofort" wichtiger ist als die schönste
  Stimme.

## B — Bildmodell und schöne Stimmen auf der GPU

**Passt, weil** ein Bildmodell die Szene versteht: Es findet die Dialogbox in jedem
Spiel, liest den Sprecher und kann Umlaute.

- Screenshot, sobald sich das Bild in der unteren Hälfte beruhigt
- Bildmodell (Qwen-VL-Klasse, lokal) liefert „Sprecher + Dialogtext oder nichts"
- Fish Speech mit Stimme je Figur
- Ton per SSH in `ptts`

| Pro | Contra |
|---|---|
| wirklich spielunabhängig | Fish (20–26 GB) und Bildmodell passen kaum gleichzeitig auf die 5090 |
| Sprecher und eigene Stimmen | GPU-Tor zu (PC-Spiel, Render) heißt: **Vorlesen fällt aus** |
| Umlaute kein Thema | langsamer: Bildmodell plus Fish, eher 2–4 s bis zum ersten Wort (geschätzt) |

- **Kosten:** keine laufenden; Strom der 5090 während der ganzen Spielsitzung.
- **Betrieb:** GPU-Reservierung je Sitzung, Konflikte mit ComfyUI und Jarvis.
- **Risiken:** VRAM, GPU-Tor, Wartezeit.
- **Variante B-Cloud:** Bildmodell über LiteLLM `cloud` (Gemini) statt lokal. Spart
  VRAM, kostet je Bild Geld und Internet und schickt Spielbilder nach außen.
- **Wann wählen:** wenn die GPU zur Spielzeit ohnehin frei ist und Stimmen je Figur
  der Kern sind.

## C — Mischform: CPU trägt, GPU veredelt

**Passt, weil** A immer läuft und B nur dort hilft, wo es etwas bringt.

- Grundweg wie A: CPU-Erkennung und CPU-Stimme, jederzeit verfügbar
- Bildmodell nur selten: beim ersten Mal in einem Spiel lernt es, wo die Dialogbox sitzt
  und wo der Name steht (Spielprofil), danach reicht die CPU
- Bildmodell als Schiedsrichter, wenn die Heuristik unsicher ist
- Fish statt CPU-Stimme, **wenn** das GPU-Tor offen ist, sonst CPU-Stimme

| Pro | Contra |
|---|---|
| fällt nie aus, wird bei freier GPU besser | am meisten zu bauen |
| Spielprofile entstehen von selbst | zwei Stimmen klingen je nach GPU-Lage verschieden |
| Sprecherstimmen möglich | |

- **Kosten:** keine laufenden.
- **Betrieb:** ein Dienst, GPU nur kurz und optional.
- **Risiken:** Komplexität; Wechsel zwischen den Stimmen kann irritieren.
- **Wann wählen:** wenn es lange halten und mit neuen Spielen wachsen soll.

## Empfehlung

**C als Ziel, A als erste Ausbaustufe.** A mit Dragon Ball zuerst zum Laufen bringen. Die
Schnittstellen so schneiden, dass Bildmodell und Fish später nur dazugesteckt werden.
Begründung: Der Nutzen hängt daran, dass es *immer* vorliest; eine schönere Stimme, die
ausfällt, sobald am PC gespielt wird, hilft dem Kind nicht.

## Gewählt

**Teilentscheidung des Menschen im Chat, 13.12.2026:** Vorlesemodus von Hand schalten,
**Bereiche je Spiel** in einem Spielprofil, im Sekundentakt mitschneiden, nur bei
Änderung im Bereich auswerten und sprechen. Damit ist die spielunabhängige Heuristik aus
A und B nicht mehr Muss: Der Grundweg ist **A mit Spielprofil**.

**Stimme, Entscheidung des Menschen im Chat, 13.12.2026:** **Pocket-TTS klein**
(`german`, int8, CPU). Sie beginnt nach 0,05 s und streamt. Im Hörtest klangen Pocket,
OmniVoice und Fish für ihn kaum verschieden, also zählt das Tempo. Fish wird damit auch in
C nicht gebraucht. Bis dahin stand hier als offene Frage: „CPU-Stimme oder Fish oder
beides wie in C".

**Profil anlegen, Entscheidung des Menschen im Chat, 13.12.2026:** von Hand in einer
Web-Oberfläche. Man holt einen Screenshot, zieht Textbereich und Erkennungsmerkmal auf,
prüft und wählt das Profil von Hand. Format: `docs/03-spielprofil.md`, erstes Profil
`profile/dragonball.yaml`. Ein Vorschlag des Profils anhand seines Merkmals ist Soll.
Bis dahin stand hier offen: „von Hand per Bereich auf einem Screenshot, oder ein
Bildmodell schlägt den Bereich einmalig vor (Teil von C)“.

Damit ist der Weg **A mit Spielprofil und Web-Oberfläche**. Ein Bildmodell wird nicht
gebraucht. Die Texterkennung liest auf dem Ausschnitt alle neun Dialogboxen samt Umlauten
wortgenau, mit PP-OCRv6 small in 0,15 s auf der CPU (gemessen 13.12.2026, `messungen.md`,
#3). (Bis dahin stand hier: „solange die Texterkennung die Umlaute schafft (#3)".)
