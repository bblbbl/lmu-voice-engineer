"""Per-language data: the words of commands and the texts of responses."""

import tomllib
from dataclasses import dataclass
from importlib.resources import files

LANGUAGES = ("ru", "en")


@dataclass(frozen=True)
class Example:
    """A command for the list in the window."""

    phrase: str  # Must be understood by the parser.
    meaning: str


@dataclass(frozen=True)
class Locale:
    lexicon: dict[str, list[str]]  # Meaning to words.
    numbers: dict[int, list[str]]
    numbers_after_tens: dict[int, list[str]]
    recognition_model: str  # A Vosk model in the models folder.
    voice: str  # A Piper voice in the models folder.
    decimal_separator: str  # For the voice.
    written_decimal_separator: str
    plural_rule: str
    units: dict[str, list[str]]  # Forms in the order of the plural rule.
    wheels: dict[str, str]
    compounds: dict[str, str]
    repairs: dict[str, str]
    responses: dict[str, str]
    failures: dict[str, str]
    ui: dict[str, str]
    examples: list[Example]

    @property
    def vocabulary(self) -> set[str]:
        """Every word a command may contain, for the speech recognizer."""
        groups = (self.lexicon, self.numbers, self.numbers_after_tens)
        return {word for group in groups for words in group.values() for word in words}


def load_locale(language: str) -> Locale:
    if language not in LANGUAGES:
        raise ValueError(f"Unsupported language: {language!r}")
    data = tomllib.loads((files(__name__) / f"{language}.toml").read_text("utf-8"))
    speech = data.pop("speech")
    for key in ("numbers", "numbers_after_tens"):
        data[key] = {int(value): words for value, words in data[key].items()}
    data["examples"] = [Example(**example) for example in data["examples"]]
    return Locale(**speech, **data)
