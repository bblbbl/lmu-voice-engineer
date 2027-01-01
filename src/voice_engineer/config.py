"""User settings, stored as a JSON file."""

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .input.bindings import Binding, binding_from_dict, binding_to_dict
from .locales import LANGUAGES

OVERLAY_SIZES = {"S": 48, "M": 64, "L": 96, "XL": 128}  # Pixels before scaling.

# The window and the assistant save from different threads.
_save_lock = threading.Lock()


class ConfigError(Exception):
    """The settings file cannot be read."""


@dataclass
class Config:
    push_to_talk: Binding | None = None  # None until the user chooses a button.
    language: str = "ru"
    microphone: str | None = None  # None for the default device of the system.
    speaker: str | None = None
    overlay: bool = False
    overlay_position: tuple[int, int] | None = None  # None until it is moved.
    overlay_size: int = OVERLAY_SIZES["M"]
    check_updates: bool = True
    updates_checked: int | None = None  # When, in seconds since 1970.
    newest_version: str | None = None  # What was found then.


def default_path() -> Path:
    base = os.environ.get("APPDATA") or Path.home() / ".config"
    return Path(base) / "voice-engineer" / "config.json"


def load_config(path: Path) -> Config:
    """Returns the defaults if the file does not exist."""
    try:
        data = json.loads(path.read_text("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected an object")
        binding = data.get("push_to_talk")
        language = data.get("language", Config.language)
        if language not in LANGUAGES:
            raise ValueError(f"Unsupported language: {language!r}")
        overlay = data.get("overlay", Config.overlay)
        if not isinstance(overlay, bool):
            raise ValueError(f"Invalid overlay: {overlay!r}")
        size = data.get("overlay_size", Config.overlay_size)
        if size not in OVERLAY_SIZES.values():
            raise ValueError(f"Invalid overlay size: {size!r}")
        check_updates = data.get("check_updates", Config.check_updates)
        if not isinstance(check_updates, bool):
            raise ValueError(f"Invalid check_updates: {check_updates!r}")
        checked = data.get("updates_checked")
        if checked is not None and type(checked) is not int:
            raise ValueError(f"Invalid updates_checked: {checked!r}")
        newest = data.get("newest_version")
        if newest is not None and not isinstance(newest, str):
            raise ValueError(f"Invalid newest_version: {newest!r}")
        return Config(
            None if binding is None else binding_from_dict(binding),
            language,
            _device(data.get("microphone")),
            _device(data.get("speaker")),
            overlay,
            _position(data.get("overlay_position")),
            size,
            check_updates,
            checked,
            newest,
        )
    except FileNotFoundError:
        return Config()
    except (OSError, ValueError) as error:
        raise ConfigError(f"Cannot read {path}: {error}") from error


def _device(value: Any) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError(f"Invalid audio device: {value!r}")
    return value


def _position(value: Any) -> tuple[int, int] | None:
    if value is None:
        return None
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(type(number) is int and abs(number) < 2**31 for number in value)
    ):
        raise ValueError(f"Invalid position: {value!r}")
    return value[0], value[1]


def save_config(config: Config, path: Path) -> None:
    with _save_lock:
        binding = config.push_to_talk
        data = {
            "push_to_talk": None if binding is None else binding_to_dict(binding),
            "language": config.language,
            "microphone": config.microphone,
            "speaker": config.speaker,
            "overlay": config.overlay,
            "overlay_position": config.overlay_position,
            "overlay_size": config.overlay_size,
            "check_updates": config.check_updates,
            "updates_checked": config.updates_checked,
            "newest_version": config.newest_version,
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        # Replace the file in one step, so that a crash cannot leave half of it.
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
        temporary.replace(path)
