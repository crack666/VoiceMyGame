# VoiceMyGame

English · [Deutsch](README.de.md)

**Reads game dialogue aloud for kids who can't read yet, right through the TV's own speakers.**

![Zelda: Tears of the Kingdom with the detected dialogue box and the selected answer, plus the two lines that are spoken](docs/bilder/zelda-erkannt.jpg)

Many games tell their story in text boxes without voice acting. A child who can't read yet
just clicks through them. VoiceMyGame watches the TV picture, notices when a dialogue box
appears, reads the text and speaks it through the TV's speakers. The TV turns the game sound
down while it talks.

The console isn't touched and the game isn't modified. VoiceMyGame only sees what the TV
shows on its HDMI input.

## What it does

- **Takes the picture from the TV.** A rooted LG TV takes a screenshot of its own HDMI input,
  about once per second.
- **Knows when to speak.** Each game has a profile that says where the dialogue box sits and
  how to recognise it. That can be a colour strip, or the top and bottom edge of a
  semi-transparent box. Exclusions keep it quiet in menus that look similar.
- **Waits for typed text.** Some games type text letter by letter. VoiceMyGame reads it once,
  when it stands still, not three times while it grows.
- **Reads answer choices.** When the cursor moves through a list of answers, it reads the
  selected one, after the question.
- **Gives characters their own voice.** It reads the speaker's name too, and the profile maps
  names to voices.
- **Speaks into the TV.** The speech goes into the TV's own audio, so there's no extra speaker
  in the living room.
- **Pause, tempo, volume.** Pause in the middle of a sentence and continue there, hear a line again,
  slow the voice down or make it louder. The sound can also go to the phone or PC that has the web
  page open, for headphones.
- **Tells you why it is silent.** "Warum liest er nicht?" checks everything from the TV connection to
  the dialogue box and answers in plain words.
- **Keeps a log you can replay.** For a week, everything it read is kept with the screenshot,
  the text and the sound. In the web page you can listen again, try the same line with another
  voice, or run the text recognition again. Nothing plays on the TV, and the log stays on your
  machine (`VORLESER_PROTOKOLL_TAGE` and `VORLESER_PROTOKOLL_MB` in `.env`).
- **New games without code.** You draw a profile on a screenshot in the web page. A gallery of
  saved screenshots doubles as a test: "Check gallery" shows whether the profile reads every
  dialogue and stays silent in every menu.

## How it works

```
Console ──HDMI──► LG TV, rooted webOS                         PC or home server, Docker
                  ┌───────────────────────────┐   one SSH     ┌──────────────────────────────┐
                  │ tv_helfer.py (python3,    │   channel     │ dialogue box on screen?      │
                  │  stdlib only)             │──screenshot──►│ text recognition (RapidOCR,  │
                  │  screenshot via luna      │               │  PP-OCRv6, CPU)              │
                  │  speech into the TV audio │◄──PCM audio───│ speech (Pocket-TTS, CPU)     │
                  └───────────────────────────┘               │ web page on port 8770        │
                                                              └──────────────────────────────┘
```

Everything runs on the CPU. The parts of the chain are measured: screenshot 0.5 s, text
recognition 0.2–0.5 s, first audio 0.05 s, audio into the TV 0.04–0.11 s. Together that is
roughly 1–2 seconds from a finished text box to the first word (measured 13 Dec 2026 on a
Ryzen 9 7950X3D, details in [docs/messungen.md](docs/messungen.md)).

## Tested with

- LG OLED C2 with rooted webOS
- Nintendo Switch: *Zelda: Tears of the Kingdom* (semi-transparent box, typed text, answer
  choices, light and dark box), a *Dragon Ball* game (voices per character), *Pokémon: Let's Go,
  Pikachu!* (conversations, game messages and battle text as separate areas, name inside the text)
- Nintendo Switch 2: the *Ocarina of Time* remake (text without any box, found by its golden arrow)
- German text and German voices

Other consoles should work the same way, as long as the TV can take a screenshot of their
picture. The PS5 sends HDCP copy protection by default; that case is untested.

## Requirements

- **An LG TV with webOS and root access over SSH**, for example via the
  [webOS Homebrew Channel](https://www.webosbrew.org/). As far as we know, the TV only hands
  out its picture with root.
- **A PC or home server with Docker** in the same network. A CPU is enough.
- **An SSH key** for root on the TV, at `~/.ssh/id_ed25519`, with the TV in
  `~/.ssh/known_hosts`.
- **Pocket-TTS** in the Hugging Face cache of the Docker host. The container runs offline and
  loads the German model from one repo and its tokenizer from a second one, both at the
  revisions pinned by `pocket-tts==4.0.1`. The first repo is gated: accept the terms on
  [kyutai/pocket-tts](https://huggingface.co/kyutai/pocket-tts), then

  ```bash
  hf download kyutai/pocket-tts languages/german/model.safetensors \
      --revision 3e82814a68665eec246ff649b14c71331f955c06
  hf download kyutai/pocket-tts-without-voice-cloning languages/german/tokenizer.json \
      --revision 4e1e0a3e611c51c0b4ed8174fc10f32a54644303
  ```

## Setup

```bash
git clone https://github.com/crack666/VoiceMyGame.git
cd VoiceMyGame
cp .env.example .env          # set VORLESER_TV=root@<ip of your TV>
docker compose up -d --build
```

Open `http://<host>:8770/` and tap a game to start reading. The container does not start on its own
after a reboot; `docker compose stop` ends it, `docker compose up -d` brings it back. `VORLESER_TON=aus` in `.env` mutes
the TV output, which helps while setting up a profile.

## Adding a game

![Profile editor: dialogue box, edges, name and a menu exclusion drawn on a screenshot](docs/bilder/profil-editor.jpg)

1. Take a screenshot while a dialogue box is on screen. Draw the text area and a feature that
   only the box has; for a semi-transparent box, draw its top and bottom edge.
2. Save a few screenshots to the gallery: some with a dialogue box, some without, especially
   menus.
3. Check the gallery. If a menu counts as a dialogue box, draw an exclusion over something only
   the menu has.
4. If the game types its text, tick "Text wird getippt".
5. Under "Stimmen", pick a voice per character, or upload a short clip (5–15 s, one speaker,
   no music) and the browser cuts and converts it. Pocket-TTS clones the timbre roughly, not
   the exact person.

![Gallery: 19 Zelda screenshots, each checked against the profile](docs/bilder/galerie.jpg)

The web page and the detailed docs are in German. The profile format is described in
[docs/03-spielprofil.md](docs/03-spielprofil.md); answer lists are set in the YAML by hand.

## Status

A personal project, built in December 2026 for a child who plays but can't read yet. It runs
on one TV at home. Requirements, trade-offs, architecture and every measurement with its
date are in [docs/](docs/) (German).

## Credits

- Text recognition: [RapidOCR](https://github.com/RapidAI/RapidOCR) with the PaddleOCR
  PP-OCRv6 models (Apache-2.0)
- Speech: [Pocket-TTS](https://github.com/kyutai-labs/pocket-tts) by Kyutai (model weights
  CC-BY-4.0)
- Voice samples: `mann.wav` rendered with Piper from
  [Thorsten-Voice](https://www.thorsten-voice.de/) (CC0); `frau`, `kind` and `alt` were
  designed with OmniVoice

The code is under the [MIT License](LICENSE). The game screenshots in `testdaten/` and
`docs/bilder/` belong to their publishers and are included only as test data and
illustration.
