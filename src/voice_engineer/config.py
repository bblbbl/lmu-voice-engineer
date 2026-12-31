"""User settings, stored as a JSON file."""

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .input.bindings import Binding, binding_from_dict, binding_to_dict
from .locales import LANGUAGES


class ConfigError(Exception):
    """The settings file cannot be read."""


@dataclass
class Config:
    push_to_talk: Binding | None = None  # None until the user chooses a button.
    language: str = "ru"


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
        return Config(
            None if binding is None else binding_from_dict(binding), language
        )
    except FileNotFoundError:
        return Config()
    except (OSError, ValueError) as error:
        raise ConfigError(f"Cannot read {path}: {error}") from error


def save_config(config: Config, path: Path) -> None:
    binding = config.push_to_talk
    data = {
        "push_to_talk": None if binding is None else binding_to_dict(binding),
        "language": config.language,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    # Replace the file in one step, so that a crash cannot leave half of it.
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
    temporary.replace(path)
