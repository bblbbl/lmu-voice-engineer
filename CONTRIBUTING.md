# Contributing

Thank you for wanting to help! You do not have to write code: the program needs people who have the game.

## Without code

- **Try it in the game** and tell us what works. Much of what we know about the interfaces of Le Mans Ultimate has not been verified yet. Start in practice, not in a race.
- **Report a problem** in [Issues](https://github.com/bblbbl/lmu-voice-engineer/issues/new/choose). The form asks for what is needed, such as the log (the **Log** button in the program). Report a security problem [privately](https://github.com/bblbbl/lmu-voice-engineer/security/advisories/new).
- **Send a report about the pit menu** if a setting is read or changed wrongly. Make it while you are in the car: `voice-engineer.exe --diagnose`, in the folder of the program. It changes nothing in the game.
- **Tell us about commands** that are not understood. Give the exact words, and what the program heard: it shows that in the window.

The log and the report may contain names of drivers. Look through them and remove what you do not want to publish.

For a new feature or a big change, open an issue first, so that your work is not wasted.

## Setting up

You need Python 3.11 or newer. The game, the buttons and the overlay work only on Windows, but the window and nearly all tests run on macOS too.

```
git clone https://github.com/bblbbl/lmu-voice-engineer.git
cd lmu-voice-engineer
python -m venv .venv
```

Activate the environment with `.venv\Scripts\activate` on Windows or `source .venv/bin/activate` on macOS, then:

```
pip install -e ".[dev]"
voice-engineer
```

The speech models are downloaded at the first start. The tests need neither them nor the game, a microphone or a wheel.

## Before you open a pull request

```
ruff check --fix
ruff format
python -m unittest discover tests
```

With `make` it is `make format` and `make test`. CI runs the same on Windows, checks that enough of the code is covered by tests, lists the changed lines that are not, and builds the installer if the program has changed.

- Open it against the `release/...` branch of the next version. If there is none, use `main`.
- Keep a pull request to one subject, and say **what you have tested and where**: only with the tests, on Windows, or in the game. "Not tested in the game" is fine, but it has to be said.
- Add tests for what you change. For a fixed bug, add one that fails without the fix.
- Everything in the repository is in English, except the commands and texts of other languages.

## What must not break

A mistake here can ruin somebody's race, so these rules are strict:

- **If in doubt, change nothing.** A command that is not clearly understood is rejected, and the driver is told so.
- **Say what is set, not what was asked for.** After a change, the setting is read back from the game.
- **The microphone is on only while the button is held.** Speech never leaves the computer.
- **Do not disturb the game.** No blocking work on the threads of the button and the sound, no SDL or pygame for controllers (they can break force feedback), nothing injected into the game.
- **Use only the local interfaces of the game**, not the online services of its developers.

[CLAUDE.md](CLAUDE.md) has the complete rules, the architecture and all we know about the game, including what is not verified. It is written for an AI assistant, but it is just as useful for people.

## Common changes

### New words for a command

Add them to `[lexicon]` in `src/voice_engineer/locales/<language>.toml`, and phrases to `tests/test_intents.py`, including similar ones that must be rejected. The speech model has to know the word: if it does not, a warning appears in the log. Every added word can make others harder to recognize, so add only what people really say.

### A new command

Follow an existing one, such as `SetRepair`, through these files:

1. `commands.py`: the command itself.
2. `intents/parser.py` and the locale files: how it is said, and an example for the list in the window.
3. `game/pit_menu.py`: reading and changing the setting.
4. `engineer/engineer.py` and `engineer/results.py`: carrying it out.
5. `responses.py` and the locale files: what is answered.

### A new language

1. Find a small [Vosk model](https://alphacephei.com/vosk/models) and a [Piper voice](https://huggingface.co/rhasspy/piper-voices). Check their licenses: many voices are not free to use. Add them to `DOWNLOADS` in `speech/models.py` and to `THIRD-PARTY.md`.
2. Translate `locales/en.toml` and add the language to `LANGUAGES` in `locales/__init__.py` and to `LANGUAGE_NAMES` in `ui/window.py`.
3. If its plurals work differently, add a rule to `responses.py`.
4. Add phrases to `tests/test_intents.py`.

### A new dependency

Its license has to be compatible with GPL-3.0. List it in `THIRD-PARTY.md`. If it has data files or DLLs, the installer may need a line in `packaging/voice-engineer.spec`.

## Releases

For maintainers. `main` always has the code of the last release. The next version is prepared in a branch of its own, such as `release/0.2.0`.

1. Create `release/0.2.0` from `main`, without changes. Like `main`, it accepts only pull requests with green checks. The first one sets `version` in `pyproject.toml`.
2. Merge the other pull requests into that branch. Dependabot opens its own against `main`: change their base to the release branch.
3. When the version is ready, open a pull request from `release/0.2.0` to `main`. Its **Installer** check has the installer to try in the game, under **Artifacts**.
4. Merge it with **a merge commit**, not squash or rebase, so that the histories do not diverge.
5. Tag `main`:

   ```
   git switch main
   git pull
   git tag v0.2.0
   git push origin v0.2.0
   ```

6. GitHub Actions compares the tag with the version, runs the tests, builds and checks the installer, and creates a **draft** release. Edit its notes, mark it as a pre-release if it has not been tested in the game, and publish it. From then on the program tells its users about the new version, also if it is a pre-release.

GitHub deletes the release branch itself after the merge.

If the workflow fails, no draft is created. For a random failure, run the failed jobs again. If the code has to change, fix it in `main` through a pull request, delete the tag (`git push --delete origin v0.2.0` and `git tag -d v0.2.0`) and tag again. Never move the tag of a published release: make a new version.

**An urgent fix** goes to a branch such as `hotfix/0.2.1` from `main`, which also raises the version. Merge it into `main` and tag it as above, then bring the fix to the current release branch, or the next version will lose it: create a branch from the release branch, merge `main` into it, keep the version of the release, and open a pull request. Merge it with a merge commit too.

## License

By contributing you agree that your work is distributed under the [GPL-3.0-or-later](LICENSE), like the rest of the project. Do not copy code from projects whose licenses do not allow that, and name the source of what you do copy.
