import argparse
import sys

from .config import Config, ConfigError, default_path, load_config, save_config
from .input import InputUnavailableError, open_devices
from .input.push_to_talk import detect_binding

BIND_TIMEOUT = 15.0


def bind() -> None:
    """Let the user choose the push-to-talk button."""
    path = default_path()
    try:
        config = load_config(path)
    except ConfigError as error:
        print(f"{error}\nStarting with new settings.")
        config = Config()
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
    args = parser.parse_args()
    if args.bind:
        try:
            bind()
        except InputUnavailableError as error:
            sys.exit(str(error))
    else:
        print("Hello, world!")


if __name__ == "__main__":
    main()
