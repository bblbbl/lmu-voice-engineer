import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

from . import log
from .config import Config, ConfigError, default_path, load_config, save_config
from .input import InputUnavailableError, open_devices
from .input.push_to_talk import detect_binding
from .locales import LANGUAGES, load_locale

BIND_TIMEOUT = 15.0


def bind(config: Config, path: Path) -> None:
    """Let the user choose the push-to-talk button."""
    devices = open_devices()
    try:
        print("Press the key or wheel button to use for push-to-talk...")
        binding = detect_binding(devices, BIND_TIMEOUT)
    finally:
        devices.close()
    if binding is None:
        sys.exit("Nothing was pressed, the settings are unchanged.")
    config.push_to_talk = binding
    save_config(config, path)
    print(f"Push-to-talk is now {binding}. Saved to {path}")


def diagnose(folder: Path) -> None:
    from .diagnostics import collect, save
    from .game.client import Client
    from .game.telemetry import TelemetryReader

    path = save(collect(Client(), TelemetryReader()), folder, datetime.now())
    print(f"Saved to {path}")
    print("It contains the driver names from the pit menu. Check it before sharing.")


def open_window(path: Path, language: str | None) -> int:
    """Returns the exit code. Whatever goes wrong is shown in a window too."""
    try:
        log.set_up(path.parent)
        from .ui.main import run
        from .ui.messages import ask_to_reset_settings

        first_run = not path.exists()
        try:
            config = load_config(path)
        except ConfigError as error:
            logging.exception("The settings cannot be read")
            if not ask_to_reset_settings(error):
                return 1
            path.replace(path.with_suffix(".broken.json"))
            config, first_run = Config(), True
        if language:
            config.language = language
            save_config(config, path)
        return run(
            config,
            lambda changed: save_config(changed, path),
            path.parent,
            first_run and not language,
        )
    except Exception as error:
        logging.exception("The program has failed")
        # If Qt is what is broken, PyInstaller shows the error itself.
        from .ui.messages import show_failure

        show_failure(error, path.parent / log.NAME)
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(prog="voice-engineer")
    parser.add_argument(
        "--bind", action="store_true", help="choose the push-to-talk button"
    )
    parser.add_argument(
        "--language", choices=LANGUAGES, help="choose the language and remember it"
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="save what the game shows to a file, without changing anything",
    )
    parser.add_argument(
        "--download-models",
        action="store_true",
        help="download the speech models for the language now, not at the first start",
    )
    parser.add_argument(
        "--console", action="store_true", help="run in the console, without the window"
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="check that the program is complete, without the game or a microphone",
    )
    args = parser.parse_args()
    path = default_path()
    if args.diagnose:
        diagnose(path.parent)
        return
    if not (args.bind or args.console or args.download_models or args.self_test):
        sys.exit(open_window(path, args.language))
    log.set_up(path.parent)

    try:
        config = load_config(path)
        if args.language:
            config.language = args.language
            save_config(config, path)
        if args.bind:
            bind(config, path)
            return
        if args.self_test:
            from .self_test import run as run_self_test

            try:
                run_self_test(config.language)
            except Exception:
                logging.exception("The self-test has failed")
                sys.exit(1)
            return
        if config.push_to_talk is None and not args.download_models:
            sys.exit("Choose a push-to-talk button first: voice-engineer --bind")

        from .speech.audio import SpeechError
        from .speech.models import ensure_models, models_folder

        try:
            try:
                ensure_models(load_locale(config.language), models_folder())
            except KeyboardInterrupt:
                sys.exit("The download was cancelled.")
            if args.download_models:
                return

            # Imported late: the speech libraries are slow to load.
            from .assistant import run

            run(config, lambda changed: save_config(changed, path))
        except SpeechError as error:
            sys.exit(str(error))
    except ConfigError as error:
        sys.exit(f"{error}\nFix or delete the file.")
    except InputUnavailableError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
