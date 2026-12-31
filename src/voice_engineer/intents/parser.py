"""Turns recognized text into a command.

The rules work on meanings, not on words, so they are the same for every
language. A phrase is rejected if anything in it is unknown or does not fit: it
is better to ask again than to change the wrong setting.
"""

from ..commands import (
    ALL_WHEELS,
    FRONT_WHEELS,
    LEFT_WHEELS,
    REAR_WHEELS,
    RIGHT_WHEELS,
    ChangeTyres,
    Command,
    Compound,
    KeepTyres,
    RefuelToFinish,
    Repair,
    SetFuel,
    SetRepair,
    SetVirtualEnergy,
    Wheel,
)
from ..locales import Locale

_SIDES = {
    "front": FRONT_WHEELS,
    "rear": REAR_WHEELS,
    "left": LEFT_WHEELS,
    "right": RIGHT_WHEELS,
}
_COMPOUNDS = {compound.value: compound for compound in Compound}

# A phrase as meanings and numbers, in the order they were said.
_Tokens = list[str | int]


class Parser:
    def __init__(self, locale: Locale) -> None:
        self._meanings = _by_word(locale.lexicon)
        self._numbers = _by_word(locale.numbers)
        self._numbers_after_tens = _by_word(locale.numbers_after_tens)

    def parse(self, text: str) -> Command | None:
        """Returns None if the phrase is not clearly one of the commands."""
        tokens = self._tokenize(text)
        if tokens is None:
            return None
        numbers = [token for token in tokens if isinstance(token, int)]
        meanings = {token for token in tokens if isinstance(token, str)}
        if numbers:
            return _parse_amount(numbers, meanings - {"and"})
        if "finish" in meanings:
            return _parse_finish(tokens, meanings)
        if "repair" in meanings:
            return _parse_repair(tokens, meanings)
        return _parse_tyres(tokens, meanings)

    def _tokenize(self, text: str) -> _Tokens | None:
        """Returns None if there is an unknown word or an impossible number."""
        tokens: _Tokens = []
        number: int | None = None  # The number being put together.
        for word in map(_normalize, text.split()):
            value = self._number(word, number)
            if value is not None:
                number = _extend(number, value)
                if number is None:
                    return None
                continue
            if number is not None:
                tokens.append(number)
                number = None
            meaning = self._meanings.get(word)
            if meaning is None and word not in self._numbers_after_tens:
                return None
            if meaning not in (None, "filler"):
                tokens.append(meaning)
        if number is not None:
            tokens.append(number)
        return tokens

    def _number(self, word: str, before: int | None) -> int | None:
        if word.isdecimal():
            return int(word)
        if word in self._numbers_after_tens and before and before % 10 == 0:
            return self._numbers_after_tens[word]
        return self._numbers.get(word)


def _parse_amount(numbers: list[int], meanings: set[str]) -> Command | None:
    if len(numbers) != 1:
        return None
    amount = numbers[0]
    is_energy = bool(meanings & {"energy", "percent"})
    is_fuel = "litres" in meanings
    if is_energy == is_fuel:
        return None  # No unit, or both: "fuel eighty" could mean either.
    if meanings - {"action", "refuel", "energy", "percent", "litres"}:
        return None
    if is_fuel:
        return SetFuel(amount)
    return SetVirtualEnergy(amount) if amount <= 100 else None


def _parse_finish(tokens: _Tokens, meanings: set[str]) -> Command | None:
    # "Fuel to the finish" in this order only. The recognizer squeezes unrelated
    # speech into its vocabulary, and a strict order rejects much of it.
    if tokens[-1] != "finish" or not meanings & {"refuel", "energy"}:
        return None
    if meanings - {"action", "refuel", "energy", "finish"}:
        return None
    return RefuelToFinish()


def _parse_repair(tokens: _Tokens, meanings: set[str]) -> Command | None:
    # Repeated words are a sign of unrelated speech.
    if len(tokens) != len(meanings):
        return None
    # "And" is often missed or heard by mistake, "damage" adds nothing.
    what = meanings - {"repair", "and", "damage"}
    if what == {"keep"}:
        return SetRepair(Repair.NONE)
    if what in ({"all"}, {"body", "suspension"}):
        return SetRepair(Repair.ALL)
    if what == {"body"}:
        return SetRepair(Repair.BODY)
    # "Do not repair the body" says nothing about the rest, and the game cannot
    # repair the suspension alone.
    return None


def _parse_tyres(tokens: _Tokens, meanings: set[str]) -> Command | None:
    if meanings - {"action", "tyres", "keep", "all", "and", *_SIDES, *_COMPOUNDS}:
        return None
    compounds = meanings & _COMPOUNDS.keys()
    if "keep" in meanings:
        # "Do not change the left tyres" says nothing about the others.
        only_keep = (
            "tyres" in meanings and not compounds and not meanings & _SIDES.keys()
        )
        return KeepTyres() if only_keep else None
    if len(compounds) > 1 or not (compounds or "action" in meanings):
        return None
    if not (compounds or "tyres" in meanings or meanings & _SIDES.keys()):
        return None
    wheels = _parse_wheels(tokens)
    if not wheels:
        return None
    return ChangeTyres(wheels, _COMPOUNDS[compounds.pop()] if compounds else None)


def _parse_wheels(tokens: _Tokens) -> frozenset[Wheel]:
    """Empty if it is not clear which wheels are meant.

    Sides narrow each other down ("front left") until "and" or a side that
    contradicts them, because the recognizer often misses a short "and": "front
    left rear right" is two wheels. Without any sides it means all wheels.
    """
    groups: list[frozenset[Wheel]] = []
    joined = False  # Whether the next side belongs to the last group.
    for token in tokens:
        if token in _SIDES:
            side = _SIDES[str(token)]
            if joined and groups[-1] & side:
                groups[-1] &= side
            else:
                groups.append(side)
            joined = True
        elif token == "and":
            joined = False
    if not groups:
        return ALL_WHEELS
    # "Front left and right" could mean the right front or the whole right side.
    if len({len(group) for group in groups}) > 1:
        return frozenset()
    return frozenset().union(*groups)


def _extend(number: int | None, value: int) -> int | None:
    """Add the next word of a number: 80, 5 is 85. None if they do not combine."""
    if number is None:
        return value
    if value == 100:
        return 100 if number == 1 else None
    if number == 0 or value == 0:
        return None
    if number % 100 == 0 and value < 100:
        return number + value
    if number % 10 == 0 and number % 100 != 10 and value < 10:
        return number + value
    return None


def _by_word(groups: dict) -> dict:
    return {_normalize(word): key for key, words in groups.items() for word in words}


def _normalize(word: str) -> str:
    return word.lower().replace("ё", "е")
