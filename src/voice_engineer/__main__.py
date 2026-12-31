import argparse
import logging
import sys
from pathlib import Path

from .config import Config, ConfigError, default_path, load_config, save_config
from .input import InputUnavailableError, open_devices
from .input.push_to_talk import detect_binding
from .locales import LANGUAGES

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


def main() -> None:
    parser = argparse.ArgumentParser(prog="voice-engineer")
    parser.add_argument(
        "--bind", action="store_true", help="choose the push-to-talk button"
    )
    parser.add_argument(
        "--language", choices=LANGUAGES, help="choose the language and remember it"
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S"
    )

    path = default_path()
    try:
        config = load_config(path)
        if args.language:
            config.language = args.language
            save_config(config, path)
        if args.bind:
            bind(config, path)
            return
        if config.push_to_talk is None:
            sys.exit("Choose a push-to-talk button first: voice-engineer --bind")

        # Imported late: the speech libraries are slow to load.
        from .app import run
        from .speech.audio import SpeechError

        try:
            run(config)
        except SpeechError as error:
            sys.exit(str(error))
    except ConfigError as error:
        sys.exit(f"{error}\nFix or delete the file.")
    except InputUnavailableError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
