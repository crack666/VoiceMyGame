# spiel-vorleser

Liest Kindern die Dialogboxen von Switch-Spielen vor, die nicht voll vertont sind. Der
gerootete LG-Fernseher liefert das Bild, crackdesk erkennt den Text und spricht ihn, der
Fernseher spielt die Ansage ab. Unabhängig vom Spiel, ohne Mods, ähnlich dem WoW-Addon
„Spoken".

## Stand

**Spec-Phase, noch kein Anwendungscode** (seit 13.12.2026). Reihenfolge nach
`TheVault/Patterns/Spec-Driven-Kickoff.md`:

| Phase | Dokument |
|---|---|
| 0–1 Idee und Anforderungen | [docs/01-anforderungen.md](docs/01-anforderungen.md) |
| 2 Szenarien, der Mensch wählt | [docs/02-tradeoffs.md](docs/02-tradeoffs.md) |
| Messwerte mit Datum | [docs/messungen.md](docs/messungen.md) |
| 3 Spec-Lock | folgt nach der Wahl |

Offene Arbeit steht in den GitHub-Issues, die Phasen sind Milestones.

## Inhalt

| Pfad | Was |
|---|---|
| `testdaten/` | Screenshots vom TV plus `faelle.yaml`: was je Bild vorgelesen werden soll. Spielbilder nur für private Tests. |
| `profile/` | Spielprofile: wo ein Spiel Dialogtext zeigt und woran man die Box erkennt. Format in `docs/03-spielprofil.md` |
| `experimente/` | Spikes der Spec-Phase, kein Anwendungscode |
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
