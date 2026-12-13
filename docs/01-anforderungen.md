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
7. **Nur beim Spielen:** Aufgenommen wird ausschließlich, solange der Switch-Eingang
   vorne ist. Bei Fernsehen, Netflix oder Menüs des TVs liest nichts mit.

## Soll

- Sprechername erkennen und je Figur eine eigene Stimme (Oolong klingt anders als Gohan).
- Spielton während der Ansage absenken; dafür hat LG den Ausgang `ptts` (gemessen
  19.09.2026).
- Möglichst ohne Einrichtung je Spiel. Wo das nicht reicht: einmalige, kleine
  Einrichtung pro Spiel durch den Elternteil.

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
- Menüs, Inventar und Questlisten vorlesen (siehe offene Fragen).

## Bekannte Stolpersteine

- Umlaute: Die RapidOCR-Standardmodelle verlieren sie (13.12.2026).
- Text, der Buchstabe für Buchstabe erscheint. Bei Dragon Ball zeigt ein Dreieck unten in
  der Box „fertig" an. Spielunabhängig bleibt: warten, bis der Text stillsteht.
- Zwischensequenzen mit fremdsprachiger Sprachausgabe und deutschen Untertiteln: Die
  Ansage liefe über die Originalstimme. Verhalten offen.
- Last auf dem TV bei Dauer-Screenshots: nicht gemessen.
- Erkennen, welcher Eingang vorne ist (HDMI-App im Vordergrund): nicht gemessen.

## Offene Fragen an den Menschen

1. **Welche Spiele zuerst?** Vorschlag: Dragon Ball Z Kakarot, weil es gerade läuft und
   die ersten Testfälle daraus stammen.
2. **Sprechername mitlesen** („Oolong: …") oder nur über die Stimme unterscheiden?
   Vorschlag: nicht mitlesen, eigene Stimme je Figur, sobald es die gibt.
3. **Nur Dialoge oder auch Menüs, Aufträge, Tutorial-Hinweise?** Vorschlag: v1 nur
   Dialoge und Hinweisboxen, Menüs später.
4. **Ein- und Ausschalten:** automatisch, sobald der Switch-Eingang vorne ist, plus
   Schalter per Jarvis („Hey Jarvis, Vorlesen aus")? Vorschlag: ja, beides.
