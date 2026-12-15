# Phase 0–1: Idee und Anforderungen

Stand 13.12.2026. Spec-Phase nach `TheVault/Patterns/Spec-Driven-Kickoff.md`: hier steht
das Problem, noch kein Stack. Die Technikwahl folgt in
[02-tradeoffs.md](02-tradeoffs.md).

## Idee (Phase 0)

Viele Switch-Spiele richten sich an Kinder (Dragon Ball, Zelda, …), sind aber nicht
voll vertont: Dialoge laufen als lange Textboxen. Ein Kind, das noch nicht oder nur
mühsam liest, braucht dann ständig einen Erwachsenen, der vorliest.

Wir liefern die Vertonung nach, ähnlich dem WoW-Addon „Spoken", aber **unabhängig vom
Spiel**: Der Fernseher sieht das Bild, wir erkennen den Dialogtext und lesen ihn vor.
Keine Spieldateien, keine Mods, kein Eingriff in Switch oder Spiel.

Voraussetzung ist seit 13.12.2026 erfüllt: Der gerootete LG C2 gibt sein Bild als
Screenshot heraus, auch vom HDMI-Eingang der Switch ([messungen.md](messungen.md)).

## Wer

| Rolle | Will |
|---|---|
| Kind (Leseanfänger) | Dialoge hören, ohne zu fragen; selbst weiterklicken, wann es will |
| Elternteil | einmal einrichten, ein- und ausschalten können, sonst nichts tun müssen |

## Aufgabe aus Sicht des Kindes

Wenn eine Textbox erscheint, höre ich sie vorgelesen, sobald sie ganz da ist. Drücke ich
weiter, hört die Stimme auf und liest die nächste Box.

## Erfolgskriterien (Muss)

1. **Rechtzeitig:** Das erste Wort kommt spätestens ~1,5 s, nachdem der Text vollständig
   angezeigt wird (Zielwert, Schätzung siehe Messungen).
2. **Richtig:** Der vorgelesene Text stimmt wörtlich, **inklusive Umlaute und ß**.
   Abgeschnittene oder zusammengeklebte Wörter zählen als Fehler.
3. **Nur Dialog:** Kampfanzeige, Schadenszahlen, Lebenspunkte und Tastenhinweise werden
   nicht vorgelesen (Testfall `kampf_anzeige.jpg`).
4. **Kein Halbsatz:** Erscheint Text Buchstabe für Buchstabe, wird erst gelesen, wenn er
   fertig ist.
5. **Weiterklicken bricht ab:** Wechselt die Box, verstummt die alte Ansage sofort.
6. **Nichts doppelt:** Dieselbe Box wird nur einmal gelesen, auch wenn sie lange steht.
7. **Nur auf Wunsch:** Aufgenommen wird ausschließlich, solange der Vorlesemodus von Hand
   eingeschaltet ist (Vorgabe 13.12.2026, unten). Zusätzlich als Sicherung: nur solange
   ein HDMI-Eingang vorne ist; die Switch steckt an HDMI 4 (`com.webos.app.hdmi4`,
   gemessen 13.12.2026). Bei Fernsehen oder Netflix liest nichts mit.
8. **Bereiche je Spiel:** Für jedes Spiel steht in einem Spielprofil, wo Dialogtext und
   Sprechername liegen und woran man erkennt, dass die Dialogbox wirklich da ist.
   Ausgewertet werden nur diese Bereiche. Format: `docs/03-spielprofil.md`.
9. **Web-Oberfläche** (Vorgabe 13.12.2026). Läuft auf crackdesk, ist nur im Heimnetz
   erreichbar und am Handy bedienbar.
   - „Screenshot holen“ zeigt das aktuelle Bild vom TV.
   - Darauf legt man ein Spielprofil an: den Textbereich und ein Erkennungsmerkmal als
     Rahmen aufziehen.
   - „Text erkennen“ und „Probe vorlesen“ prüfen das Profil sofort.
   - Ein Tipp auf ein Profil schaltet das Vorlesen mit diesem Profil ein, „Aus“ schaltet
     es ab. Das Profil wird von Hand gewechselt.
   - Ein Verlauf zeigt die zuletzt erkannten und vorgelesenen Texte.

## Soll

- Sprechername erkennen und je Figur eine eigene Stimme (Oolong klingt anders als Gohan).
- Spielton während der Ansage absenken; dafür hat LG den Ausgang `ptts` (gemessen
  19.09.2026).
- Profil von selbst vorschlagen: Taucht eine Box auf, deren Merkmal zu einem anderen
  Profil passt, schlägt die Web-Oberfläche den Wechsel vor. Der TV kennt nur „HDMI 4“,
  die Switch meldet das Spiel nicht.
- Später zusätzlich schalten per Jarvis („Hey Jarvis, Vorlesen an“) oder Home Assistant.
  (Bis 13.12.2026 stand hier als Soll nur: „Ein Spielprofil anzulegen ist für den
  Elternteil einfach (etwa: auf einem Screenshot den Bereich aufziehen)“; das ist jetzt
  Muss 9.)

## Vorgaben des Menschen (im Chat, 13.12.2026)

- **Vorlesemodus von Hand ein- und ausschalten.** Ersetzt den Vorschlag „automatisch,
  sobald der Switch-Eingang vorne ist". Womit geschaltet wird (Jarvis-Sprachbefehl,
  Knopf in Home Assistant, Handy), ist noch offen.
- **Bereiche pro Spiel definieren**, weil der Text je Spiel anders liegt. Ersetzt den
  Vorschlag „möglichst ohne Einrichtung je Spiel".
- **Ablauf bei eingeschaltetem Modus:** im Sekundentakt mitschneiden, die Bereiche des
  Spiels auswerten, bei einer Änderung Text erkennen, sprechen, am TV ausgeben.
- **Sprechername nicht vorlesen.** Er ergibt sich aus dem Kontext („Frau mit Angst vor
  Bevölkerungsschwund", „Lebhafter Schwätzer" sind Namen, kein Dialogtext).
- **Nur Dialogboxen.** Sprechblasen im Spiel sind zu vernachlässigen, Untertitel ohne Box
  braucht es auch nicht, Menüs, Aufträge und Tutorial-Hinweise ebenso wenig.
- **Web-Oberfläche** zum Anlegen und Wählen der Spielprofile, Profil von Hand wechseln
  (Muss 9). Den Vorschlag dazu (Prüfknöpfe, Profil wählen = Vorlesen an, Verlauf,
  automatische Erkennung erst später) hat der Mensch angenommen.
- **Erstes Profil: Dragon Ball** mit den orangen Dialogboxen (`profile/dragonball.yaml`).
- **Stimme:** die, die am schnellsten antwortet und gut verständlich ist. Nach dem Hörtest
  vom 13.12.2026 (sechs Stimmen, `docs/messungen.md`): **Pocket-TTS klein (`german`,
  int8) auf der CPU.** Der Mensch hörte kaum Unterschiede zu OmniVoice und Fish, also
  zählt das Tempo.

Folge für Muss 1 (gemessen 13.12.2026, `messungen.md`): Bei 1 s Takt kommt im Mittel 0,5 s
Wartezeit dazu, bis eine fertige Box überhaupt aufgenommen wird.

| Glied | Dauer |
|---|---|
| Warten auf den nächsten Screenshot (Mittel) | 0,5 s |
| Screenshot | 0,53 s |
| Texterkennung (PP-OCRv6 small auf dem Ausschnitt, #3) | 0,15–0,18 s |
| Stimme und Tonweg | 0,1–0,16 s |
| Stille, mit der Pocket jeden Satz beginnt | 0,27–0,47 s |

Damit liegen wir bei rund **1,55–1,85 s** bis zum ersten Wort. Wird die Stille am Satzanfang
abgeschnitten, sind es **1,3–1,4 s**, und die ~1,5 s halten. (Bis 13.12.2026, 18:38 stand
hier Texterkennung 0,45–1,0 s und damit 1,9–2,7 s, „die ~1,5 s halten nur, wenn … die
Texterkennung auf dem Ausschnitt schneller wird (#3)".)

(Bis 13.12.2026 abends stand hier: „Ob ~1,5 s bis zum ersten Wort dann noch halten, zeigt
Issue #4.")

## Rahmen

- Fernseher: LG OLED77C22LB im Wohnzimmer, root per SSH, schwache CPU. Schwere
  Rechenlast gehört auf crackdesk.
- crackdesk (RTX 5090) teilt die GPU mit Spielen, ComfyUI und Jarvis. GPU-Arbeit nur über
  das GPU-Tor; das Tor kann mitten in der Spielsitzung zugehen.
- Fish Speech belegt 20–26 GB VRAM. Fish und ein großes Bildmodell passen kaum
  gleichzeitig auf die Karte.
- Alles lokal im Haus. Die Spielbilder bleiben im LAN.
- Spielsprache Deutsch.

## Nicht-Ziele (erste Version)

- Übersetzen.
- Originalstimmen nachbilden.
- Andere Fernseher oder das Kinderzimmer. Dort bräuchte es eine HDMI-Capture-Karte;
  später denkbar.
- **Handheld-Modus der Switch:** Das Bild ist dann nicht am TV.
- Menüs, Inventar, Questlisten und Tutorial-Hinweise vorlesen: nur Dialoge (Entscheidung
  13.12.2026).
- Sprechblasen und Untertitel ohne Box.

## Bekannte Stolpersteine

- Umlaute: Die RapidOCR-Standardmodelle verlieren sie (13.12.2026).
- Text, der Buchstabe für Buchstabe erscheint: gibt es in Dragon Ball nicht, die Box
  blendet als Ganzes ein. Bis 13.12.2026 nachmittags stand hier, ein Dreieck unten in der
  Box zeige „fertig" an. Das Dreieck heißt aber „weitere Seite folgt" und fehlt auf der
  letzten Seite. Regel daher: lesen, wenn der Textbereich ein Bild lang stillsteht.
  Mit dem Merkmal aus dem Spielprofil entfällt das Warten auf ein zweites Bild: Eine halb
  eingeblendete Box besteht das Merkmal nicht (Fall `box_blendet_ein`, 13.12.2026).
- Neben der Dialogbox kennt Dragon Ball **Sprechblasen** an wechselnden Orten und
  **Untertitel** ohne Box, beide nur 1–3 s sichtbar (Mitschnitt 13.12.2026).
- Zwischensequenzen mit fremdsprachiger Sprachausgabe und deutschen Untertiteln: Die
  Ansage liefe über die Originalstimme. Verhalten offen.
- Last auf dem TV bei Dauer-Screenshots: nicht gemessen.
- Erkennen, welcher Eingang vorne ist (HDMI-App im Vordergrund): nicht gemessen.

## Offene Fragen an den Menschen

1. ~~Welche Spiele zuerst?~~ Entschieden 13.12.2026: **Dragon Ball** als erstes
   Spielprofil. Weitere Spiele legt der Mensch später selbst über die Web-Oberfläche an.
2. ~~Sprechername mitlesen?~~ Entschieden 13.12.2026: **nein**. Der Name gehört nicht
   zum Dialogtext, man sieht ja, mit wem man spricht. Im Spielprofil steht er als eigener
   Bereich, damit er nie im Text landet; höchstens später für die Stimmwahl.
5. ~~Sprechblasen und Untertitel auch vorlesen?~~ Entschieden 13.12.2026: **erst einmal
   nur die Dialogboxen.** Sprechblasen sind zu vernachlässigen, Untertitel braucht es auch
   nicht. (Bis zum Abend stand hier zu den Untertiteln: „bleiben außen vor, bis die Boxen
   laufen".) Am 15.12.2026 bestätigt, nachdem der Vorleser am 14.12. beim Spielen zwei
   Sprechblasen übergangen hatte: „die speech bubbles in Dragon Ball wollen wir nicht“.
3. ~~Nur Dialoge oder auch Menüs, Aufträge, Tutorial-Hinweise?~~ Entschieden 13.12.2026:
   **nur Dialoge.** Weitere Bereiche lassen sich später als zusätzlicher Rahmen im
   Spielprofil anlegen. (Bis dahin stand hier der Vorschlag „v1 nur Dialoge und
   Hinweisboxen, Menüs später".)

Damit sind alle offenen Fragen beantwortet (13.12.2026).
4. ~~Ein- und Ausschalten automatisch oder von Hand?~~ Entschieden 13.12.2026: von
   Hand, **über die Web-Oberfläche** am Handy: Profil antippen = an, „Aus“ = aus. (Bis
   dahin stand hier als offener Vorschlag: Jarvis plus ein Schalter in Home Assistant;
   das ist jetzt Soll.)
