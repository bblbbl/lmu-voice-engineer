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
- Diagnose: `voice-engineer --diagnose` saves the pit menu, how we understand it, and telemetry to `%APPDATA%\voice-engineer`, changing nothing. The log is in the same folder. Neither belongs in the repository: they contain driver names.
- CI: GitHub Actions runs the tests on Windows for every pull request and every push to `main` and `release/*`, or by hand for any other branch, including those skipped on other systems. There is no game, microphone or wheel there.
- Installer: `.github/workflows/installer.yml` builds it in pull requests, installs it on a clean Windows and runs `voice-engineer --self-test`, which says a command and recognizes it. A new library with data files or DLLs may need a line in `packaging/voice-engineer.spec`.
- Releases: work goes to a `release/X.Y.Z` branch if there is one, otherwise to `main`; urgent fixes go to `hotfix/X.Y.Z` from `main`. A tag `vX.Y.Z` on `main` starts `.github/workflows/release.yml`, which creates a draft release. Only the user tags and publishes. The steps are in `CONTRIBUTING.md`.
- Updates: `updates.py` asks the GitHub API for releases once a day, unless it is turned off, and the window shows a link to the page of a newer one. It downloads nothing and must never distract during a race: no voice, no overlay, no dialogs.
- Errors: the packaged program has no console, so `sys.stderr` is None and nothing may be reported only by printing. What prevents the start is shown by `ui/messages.py`; everything else goes to the log, which the main window can show.
- Dependencies: `pip-audit` looks for known vulnerabilities every week, on `main` and when `pyproject.toml` changes in a pull request. Dependabot proposes updates of packages and GitHub Actions.
- Models: not in git. At the first start `speech/models.py` downloads those of the chosen language to `%LOCALAPPDATA%\voice-engineer\models` (`%PROGRAMDATA%` if the user name is not ASCII, because Vosk may fail to open such a path; not verified) and checks their SHA-256. `voice-engineer --download-models` does only that. If the repository has a `models/` folder, it is used instead; create an empty one to download there. A new model needs an entry in `DOWNLOADS`.
- Run: `voice-engineer` (or `make run`, with options in `ARGS="..."`) opens the window; `--console` runs without it. Outside Windows the window opens too, but buttons cannot be read. `--language en` or `--language ru` switches the language and remembers it; the first start asks for it.
- Choose the push-to-talk button (Windows only): `voice-engineer --bind`. It is saved to `%APPDATA%\voice-engineer\config.json`.
- Test: `python -m unittest discover tests` (or `make test`, which uses `.venv` without activating it)
- Style: Ruff checks and formats the code; its version is pinned in `pyproject.toml`. Run `make format` before committing, `make lint` only checks. CI fails if anything is left.
- Coverage: `pip install -e ".[dev]"`, then `make coverage`. CI fails below 90%, measured on Windows; elsewhere the Windows-only code is not covered and the number is lower. In a pull request, the summary of the run also lists the changed lines that are not covered; this does not fail it.

## Rules

- Everything in the repository is in English: code, comments, docs, commit messages. The only exception is user-facing Russian language data (command phrases, spoken responses) and tests for it.
- The microphone is captured **only while the push-to-talk button is held**. No always-on listening, wake words or background recording.
- The assistant speaks only in response to a push-to-talk request. Proactive callouts are out of scope for now.
- Push-to-talk can be bound to a keyboard key or a steering wheel / controller button, and must work while the game has focus.
- Do not read controllers through SDL or pygame: SDL opens them exclusively and resets force feedback, which can break it in the game. `input/windows.py` uses DirectInput in non-exclusive mode, and polls instead of installing a keyboard hook.
- Never let the assistant disturb the game: no blocking work on the input or audio threads, low CPU use, and assume the GPU is busy rendering.
- If a command is not understood with confidence, change nothing and say so. A wrong pit stop setting can ruin a race.
- After changing a setting, re-read it from the game and confirm the actual value aloud. Do not confirm what was merely requested.
- The game may be closed, in a menu, or restarted at any time. Handle this without crashing and reconnect automatically.

## LMU interfaces

These notes come from reading third-party open-source tools and have **not been verified against a running game**. Check them against a real response before relying on details, and correct this section when you do.

### Telemetry (read): shared memory

- LMU has a built-in shared memory interface; the mapping is named `LMU_Data`.
- The official C++ header ships with the game in `Support\SharedMemoryInterface`. It is the source of truth for struct layouts.
- [pyLMUSharedMemory](https://github.com/TinyPedal/pyLMUSharedMemory) (MIT) provides ctypes bindings. Its struct layouts are copied to `game/lmu_shared_memory`; do not edit them.
- Do not open the memory with `mmap.mmap(-1, size, name)`: that creates it when the game is not running. Use `game/shared_memory.py`.
- Copy the buffer before reading it; the game can update it mid-read.

### Pit menu (read/write): local REST API

Base URL `http://localhost:6397`, available only while the game runs. It is not a documented public API, so game updates may break it.

- `GET /rest/garage/PitMenu/receivePitMenu` returns a list of menu items.
- `POST /rest/garage/PitMenu/loadPitMenu` takes the same full list back with modified values.

To change a setting: GET the list, find the item by `name`, change its `currentSetting`, POST the whole list.

- `currentSetting` is a zero-based index into the item's `settings` list, whose entries have a `text` label. Look up the index by label; do not hardcode it.
- For `VIRTUAL ENERGY:`, existing tools treat `currentSetting` directly as a percentage.
- Known names, including the trailing colon: `VIRTUAL ENERGY:`, `FUEL RATIO:`, `FUEL:`, `TIRES:`, `FL TIRE:` / `FR` / `RL` / `RR`, `FL PRESS:` / `FR` / `RL` / `RR`, `DAMAGE:`, `REPLACE BRAKES:`, `DRIVER:`.
- Learned from how Simulator Controller reads the menu: fuel in litres = `FUEL RATIO:` text * `VIRTUAL ENERGY:` percent; setting 0 of the tyre items means no change; tyre settings carry the compound in a `type` field; `FUEL:` texts look like `80L/12 laps`.
- `DAMAGE:` has three options, confirmed by the user: nothing, bodywork, everything. The labels come from other tools: `Do Not Repair`, `Repair Body`, `Repair All`, and `N/A` when there is nothing to repair; the item may also be missing then. They are matched by the words in the label.
- Items differ by car (e.g. virtual energy or plain fuel), so treat a missing item as "not available for this car".
- Fuel labels may be in litres or gallons.

Use only the local game API. Do not call Studio 397's online services.

## First version: refuelling, tyres and repairs

Commands are defined in `commands.py`. Other pit settings come later.

- Refuelling values are always absolute: the state after the stop. There are no "add 10 litres" commands.
- **Refuelling to the finish is the main feature.** Per lap, measure the fuel used (`mFuel`, litres) and the virtual energy used (`mVirtualEnergy`, a fraction) from shared memory. Then, for the laps left after the stop plus one spare lap:
  - fuel needed = laps * fuel per lap; energy needed = laps * energy per lap, in percent;
  - fuel ratio = litres per percent of energy = fuel per lap / energy per lap, rounded up to an available option;
  - some races cap the ratio to force a stop (e.g. 0.76 at Indianapolis, 60 minutes). Take the highest ratio in the menu, and raise energy to fuel needed / ratio, so that enough fuel goes in;
  - if that is over 100%, set 100% and say that it will not reach the finish and how many laps it gives.
- Consumption is the average of the last 10 laps (at least 3), with no filtering of "clean" laps: yellow flags in LMU do not limit speed. Fuel added in the pits is not counted, and the lap time is the median, so that a stop does not make the race look shorter.
- Cars without virtual energy (a plain `FUEL:` item in litres) are supported too: only the fuel is calculated.
- The stop is assumed to be at the end of the current lap. A timed race ends when the leader crosses the line after the clock runs out, so the laps left depend on the leader's pace too.
- Not verified in the game: the rule about the leader, that `FUEL:` is the total after the stop, that the menu's `FUEL RATIO:` `settings` list contains only the values allowed in the race.
- Repairs: nothing, bodywork or everything. "Suspension" is a known word only to reject it alone, as the game cannot repair just that, and to understand "body and suspension" as everything. "Do not repair the body" is rejected, because it says nothing about the rest. An option the menu does not have is reported and nothing is changed.
- Tyres: most classes have only medium and wet; hypercars also have soft and hard. Offer what the menu contains.

## Architecture

Keep these concerns separate so each can be replaced and tested alone:

1. **Input:** push-to-talk detection, keyboard and wheel.
2. **Speech to text:** audio captured during push-to-talk to text.
3. **Intent parsing:** text to a typed, language-independent command. Russian and English phrases map to the same commands.
4. **Game access:** the only layer that knows about shared memory and REST.
5. **Command handling:** validates and executes commands, produces a language-independent result.
6. **Responses and text to speech:** result to a localized phrase to audio.
7. **Status:** `status.py` turns events into one `State` for the interface. `assistant.py` runs everything and changes settings without a restart. The interface (`ui/`) talks only to these two.

Phrases and responses live in per-language data, not in logic, so that adding a language does not require changing command handling.

### Audio devices

- PortAudio lists devices once, when it is initialized. `speech/devices.py` initializes it again to find new ones, which breaks open streams: `App` closes the microphone and waits for a reply in progress first.
- On Windows only the MME interface is used, because it converts any sample rate. It cuts names to 31 characters, and the cut name is what the settings keep.
- A chosen microphone that is not connected is reported, and never replaced by another one. Without the chosen output the reply is played on the default device.
- Not verified on Windows with real devices.

### Recognition findings

Measured with macOS voices and the small Vosk models, not with a real microphone:

- With a closed vocabulary Vosk squeezes any speech into it, and its confidence is of little use: correct commands often score 0.3-0.6. Safety comes from the strict parser, which rejects a phrase if any word is unknown or does not fit. Do not relax it without checking unrelated speech too.
- Short words get lost or confused: Russian "и", English "to" / "two". Do not let a meaning depend on them alone.
- Words the model does not know cannot be recognized (e.g. "заправь"). `Recognizer` logs a warning about them.

## Development

- Development may happen on macOS, where neither the game nor Windows APIs exist. Keep Windows-only imports inside the input and game access layers, and put those layers behind interfaces with fakes.
- Unit tests must run on any OS without the game, a microphone or a wheel. Use recorded API responses as fixtures.
- Test intent parsing in both languages, including numbers spoken as words ("eighty litres", "восемьдесят литров").
- State clearly when a change has not been tested on Windows with the game running.

## Open decisions

Ask the user before settling these; record the outcome here.

- Speech-to-text engine: Vosk, chosen provisionally, with `sounddevice` for microphone capture. Confirm it by testing recorded commands in both languages before relying on it.
- Text-to-speech engine: Piper (`piper-tts`), decided. Voices: `ru_RU-denis-medium` and `en_US-joe-medium`; their datasets and base model are CC0. Check the `MODEL_CARD` before using another voice, many are non-commercial or of unknown license.
- Project license: GPL-3.0-or-later, decided, because Piper requires GPL. Every dependency or reused code must be compatible with it: list a new one in `THIRD-PARTY.md`, and if its package has no license text, a test fails until the text is added to `licenses/` and `packaging/collect_licenses.py`. TinyPedal is GPL-3.0, so its code may be reused with attribution; Simulator Controller is mostly CC BY-NC-SA 4.0, so do not copy code from it.
- User interface: PySide6 (Qt), decided; only `PySide6-Essentials` is needed. The main window is in `ui/`: `controller.py` runs blocking tasks on a worker thread, `window.py` only shows. Its texts and the list of commands are in the locale files, and a test parses every listed command. The overlay (`ui/overlay.py`), switched on and off in the main window, has not been verified over the game, which has to be in a borderless window. It is a small icon of the current `State`, told apart by shape and not only by colour; it must let clicks through, never take the focus, and not be injected into the game.
- Packaging for end users: a Windows installer, decided: PyInstaller and Inno Setup, in `packaging/`. It installs for all users, so that the path has no Cyrillic user name. The installer has two programs: `LMU Voice Engineer.exe` with the window and `voice-engineer.exe` for the console. It is not signed.
