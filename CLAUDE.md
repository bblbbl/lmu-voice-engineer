# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project

Voice Engineer is an open-source, push-to-talk voice assistant for the racing simulator **Le Mans Ultimate (LMU)**. It reads the telemetry the game exposes and changes pit stop settings on the driver's command.

- **Core feature:** control pit stop settings by voice (fuel / virtual energy, tyres, pressures, repairs, brakes, driver).
- **Secondary feature:** speak race state on request (e.g. remaining fuel, gaps, position, tyre wear, weather).
- **Languages:** Russian and English, for both recognition and speech.
- **Platform:** Windows only, because the game is. Written in Python.

Status: early development. Run these inside a virtual environment:

- Setup: `pip install -e .`
- Models: not in git, kept in `models/`. Unpack `vosk-model-small-ru-0.22` and `vosk-model-small-en-us-0.15` from https://alphacephei.com/vosk/models there, and add the `.onnx` and `.onnx.json` files of the voices `ru_RU-denis-medium` and `en_US-joe-medium` from https://huggingface.co/rhasspy/piper-voices.
- Run: `voice-engineer`
- Test: `python -m unittest discover tests` (or `make test`, which uses `.venv` without activating it)

## Rules

- Everything in the repository is in English: code, comments, docs, commit messages. The only exception is user-facing Russian language data (command phrases, spoken responses) and tests for it.
- The microphone is captured **only while the push-to-talk button is held**. No always-on listening, wake words or background recording.
- The assistant speaks only in response to a push-to-talk request. Proactive callouts are out of scope for now.
- Push-to-talk can be bound to a keyboard key or a steering wheel / controller button, and must work while the game has focus.
- Never let the assistant disturb the game: no blocking work on the input or audio threads, low CPU use, and assume the GPU is busy rendering.
- If a command is not understood with confidence, change nothing and say so. A wrong pit stop setting can ruin a race.
- After changing a setting, re-read it from the game and confirm the actual value aloud. Do not confirm what was merely requested.
- The game may be closed, in a menu, or restarted at any time. Handle this without crashing and reconnect automatically.

## LMU interfaces

These notes come from reading third-party open-source tools and have **not been verified against a running game**. Check them against a real response before relying on details, and correct this section when you do.

### Telemetry (read): shared memory

- LMU has a built-in shared memory interface; the mapping is named `LMU_Data`.
- The official C++ header ships with the game in `Support\SharedMemoryInterface`. It is the source of truth for struct layouts.
- [pyLMUSharedMemory](https://github.com/TinyPedal/pyLMUSharedMemory) (MIT) provides ctypes bindings.
- Copy the buffer before reading it; the game can update it mid-read.

### Pit menu (read/write): local REST API

Base URL `http://localhost:6397`, available only while the game runs. It is not a documented public API, so game updates may break it.

- `GET /rest/garage/PitMenu/receivePitMenu` returns a list of menu items.
- `POST /rest/garage/PitMenu/loadPitMenu` takes the same full list back with modified values.

To change a setting: GET the list, find the item by `name`, change its `currentSetting`, POST the whole list.

- `currentSetting` is a zero-based index into the item's `settings` list, whose entries have a `text` label. Look up the index by label; do not hardcode it.
- For `VIRTUAL ENERGY:`, existing tools treat `currentSetting` directly as a percentage.
- Known names, including the trailing colon: `VIRTUAL ENERGY:`, `FUEL RATIO:`, `FUEL:`, `TIRES:`, `FL TIRE:` / `FR` / `RL` / `RR`, `FL PRESS:` / `FR` / `RL` / `RR`, `DAMAGE:`, `REPLACE BRAKES:`, `DRIVER:`.
- Items differ by car (e.g. virtual energy or plain fuel), so treat a missing item as "not available for this car".
- Fuel labels may be in litres or gallons.

Use only the local game API. Do not call Studio 397's online services.

## Architecture

Keep these concerns separate so each can be replaced and tested alone:

1. **Input:** push-to-talk detection, keyboard and wheel.
2. **Speech to text:** audio captured during push-to-talk to text.
3. **Intent parsing:** text to a typed, language-independent command. Russian and English phrases map to the same commands.
4. **Game access:** the only layer that knows about shared memory and REST.
5. **Command handling:** validates and executes commands, produces a language-independent result.
6. **Responses and text to speech:** result to a localized phrase to audio.

Phrases and responses live in per-language data, not in logic, so that adding a language does not require changing command handling.

## Development

- Development may happen on macOS, where neither the game nor Windows APIs exist. Keep Windows-only imports inside the input and game access layers, and put those layers behind interfaces with fakes.
- Unit tests must run on any OS without the game, a microphone or a wheel. Use recorded API responses as fixtures.
- Test intent parsing in both languages, including numbers spoken as words ("eighty litres", "восемьдесят литров").
- State clearly when a change has not been tested on Windows with the game running.

## Open decisions

Ask the user before settling these; record the outcome here.

- Speech-to-text engine: Vosk, chosen provisionally, with `sounddevice` for microphone capture. Confirm it by testing recorded commands in both languages before relying on it.
- Text-to-speech engine: Piper (`piper-tts`), decided. Voices: `ru_RU-denis-medium` and `en_US-joe-medium`; their datasets and base model are CC0. Check the `MODEL_CARD` before using another voice, many are non-commercial or of unknown license.
- Project license: GPL-3.0-or-later, decided, because Piper requires GPL. Every dependency or reused code must be compatible with it: TinyPedal is GPL-3.0, so its code may be reused with attribution; Simulator Controller is mostly CC BY-NC-SA 4.0, so do not copy code from it.
- User interface (console, tray or window) and packaging for end users.
