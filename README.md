# LMU Voice Engineer

A push-to-talk voice assistant for the racing simulator **Le Mans Ultimate**. Hold a button on the wheel, say what you want, and it changes your pit stop settings and tells you what is set now.

> "Fuel to the finish."
>
> "89 percent, 68 litres, enough to finish."

It understands and speaks **English** and **Russian**, works offline and is free.

> [!WARNING]
> **Early development.** The program has not been tested with the game yet, and there is no release so far. When you try it, check the pit menu before you rely on it in a race.

![The main window: settings and commands](docs/window.png)

## What you can say

| Say | What it does |
|---|---|
| "Fuel to the finish" | Calculates and sets the fuel and virtual energy to finish the race, with one spare lap |
| "Energy eighty percent" | Sets the virtual energy you will have after the stop |
| "Fuel sixty litres" | Sets the fuel you will have after the stop, for cars without virtual energy |
| "Change all tyres", "Change tyres to medium" | Changes all tyres, to the same type or to another one |
| "Change left tyres", "Change front left" | Changes only some of the tyres |
| "Keep tyres" | Leaves the tyres that are on the car |
| "Repair everything", "Repair the body", "No repairs" | Chooses what is repaired |

The full list, in the language you have chosen, is in the program. "Fuel to the finish" needs at least three laps of the race to learn your consumption.

If a command is not understood, nothing is changed. After a change, the program reads the setting back from the game, so you hear what is really set.

## Installation

You need 64-bit Windows and a microphone.

1. Download the installer from [Releases](https://github.com/bblbbl/lmu-voice-engineer/releases) and run it.
2. Windows may warn you about an unknown publisher, because the program is not signed. Choose **More info**, then **Run anyway**.
3. Start the program and choose a language. It downloads the speech models, about 110 MB, once for each language.
4. Choose a push-to-talk button: any key or any button of a wheel, button box or gamepad.

Then get in the car, hold the button, say a command and release.

## Overlay

A small icon over the game shows what the program is doing. Turn it on in the settings, where you can also move and resize it. The game has to run in a borderless window.

![The states: not ready, waiting, listening, working, done, failed](docs/states.png)

## Privacy

- The microphone is on **only while you hold the button**.
- Speech is recognized on your computer. Recordings are not saved or sent anywhere.
- The internet is used only to download the speech models.
- The log stays on your computer. It contains the text of your commands and may contain names of drivers, so look through it before you share it.

## If something goes wrong

- **"Not ready"**: the window says why. Usually the game is not running or you are not in the car.
- **The overlay is not visible**: switch the game to a borderless window.
- **Anything else**: press **Log** in the program and [open an issue](https://github.com/bblbbl/lmu-voice-engineer/issues). If a setting is changed wrongly, also attach a report about the pit menu. Make it while you are in the car; it changes nothing in the game:

  ```
  "C:\Program Files\LMU Voice Engineer\voice-engineer.exe" --diagnose
  ```

  It prints where the report is saved. The report contains names of drivers from the pit menu.

## Development

You need Python 3.11 or newer. The game, the buttons and the overlay work only on Windows, but the tests and the window run on macOS too.

```
git clone https://github.com/bblbbl/lmu-voice-engineer.git
cd lmu-voice-engineer
python -m venv .venv
```

Activate the environment with `.venv\Scripts\activate` on Windows or `source .venv/bin/activate` on macOS, then:

```
pip install -e ".[dev]"
python -m unittest discover tests
voice-engineer
```

Before you open a pull request, run `ruff check --fix` and `ruff format`: CI checks both.

The architecture, the rules and what is known about the interfaces of the game are described in [CLAUDE.md](CLAUDE.md).

## License

[GPL-3.0-or-later](LICENSE). The software and the speech models it is made with are listed in [THIRD-PARTY.md](THIRD-PARTY.md).

This is an unofficial project. It is not affiliated with Studio 397, Motorsport Games or the organizers of the 24 Hours of Le Mans.
