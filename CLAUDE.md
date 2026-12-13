# spiel-vorleser — Hinweise für Agenten

- **Spec-Phase.** Kein Anwendungscode, kein Scaffolding, bis `docs/02-tradeoffs.md`
  unter „Gewählt" eine Wahl des Menschen trägt und der Spec-Lock (Phase 3) steht.
  Spikes nach `experimente/` sind erlaubt.
- **Der TV ist echt.** Screenshots sind unsichtbar, aber ein Ton auf `ptts` senkt im
  Wohnzimmer den Spielton ab, während ein Kind spielt. Ansagen am TV nur nach Bescheid
  im Chat.
- `luna-send` über SSH nur mit `ssh -tt` (sonst rc 0 ohne Antwort), siehe
  `docs/messungen.md`.
- Messwerte nur mit Datum, in `docs/messungen.md`.
- GPU-Arbeit (Bildmodell, Fish) nur über `D:\ai\CrackAgent\gpu-tor.ps1`.
