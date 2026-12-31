"""Typed access to the raw pit menu of the game."""

import copy
import re
from typing import Any, TypeVar

from ..commands import Compound, Repair, Wheel
from .client import ClientError, GameResponseError
from .client import PitMenu as RawPitMenu

_T = TypeVar("_T")

_ENERGY = "VIRTUAL ENERGY:"
_FUEL_RATIO = "FUEL RATIO:"
_FUEL = "FUEL:"
_ALL_TYRES = "TIRES:"
_TYRES = {
    Wheel.FRONT_LEFT: "FL TIRE:",
    Wheel.FRONT_RIGHT: "FR TIRE:",
    Wheel.REAR_LEFT: "RL TIRE:",
    Wheel.REAR_RIGHT: "RR TIRE:",
}
_DAMAGE = "DAMAGE:"
_NO_CHANGE = 0  # The first setting of every tyre item.
_COMPOUND_WORDS = {
    "soft": Compound.SOFT,
    "medium": Compound.MEDIUM,
    "hard": Compound.HARD,
    "wet": Compound.WET,
    "rain": Compound.WET,
}
_REPAIR_WORDS = {
    "not": Repair.NONE,
    "no": Repair.NONE,
    "all": Repair.ALL,
    "body": Repair.BODY,
}
_LITRES_PER_GALLON = 3.785411784


class SettingUnavailableError(ClientError):
    """This car or race does not offer the setting."""


class PitMenu:
    """An editable copy of the menu. Changes reach the game only when `raw` is sent.

    Unexpected contents raise GameResponseError.
    """

    def __init__(self, raw: RawPitMenu) -> None:
        self.raw = copy.deepcopy(raw)

    @property
    def uses_energy(self) -> bool:
        return self._find(_ENERGY) is not None

    @property
    def energy(self) -> int:
        """Percent after the stop."""
        return self._current(_ENERGY)

    @energy.setter
    def energy(self, percent: int) -> None:
        self._select(_ENERGY, percent)

    @property
    def fuel_ratios(self) -> list[float]:
        """The ratios this race allows, in litres per percent of energy."""
        return [_number(text) for text in self._texts(_FUEL_RATIO)]

    @property
    def fuel_ratio(self) -> float:
        return self._chosen(_FUEL_RATIO, self.fuel_ratios)

    @fuel_ratio.setter
    def fuel_ratio(self, ratio: float) -> None:
        self._select(_FUEL_RATIO, self.fuel_ratios.index(ratio))

    @property
    def fuel_options(self) -> list[float]:
        """Litres after the stop, for cars without virtual energy."""
        return [_litres(text) for text in self._texts(_FUEL)]

    @property
    def fuel(self) -> float:
        return self._chosen(_FUEL, self.fuel_options)

    @fuel.setter
    def fuel(self, litres: float) -> None:
        self._select(_FUEL, self.fuel_options.index(litres))

    @property
    def tyres(self) -> dict[Wheel, Compound | None]:
        """The compound to be fitted to each wheel, None for no change."""
        tyres = {}
        for wheel, name in _TYRES.items():
            tyres[wheel] = self._chosen(name, self._compounds(name))
            if tyres[wheel] is None and self._current(name) != _NO_CHANGE:
                raise GameResponseError(f"{name} is set to an unknown compound")
        return tyres

    @property
    def tyre_options(self) -> dict[Wheel, list[Compound | None]]:
        """The settings of each wheel: None is no change or an unknown compound."""
        return {wheel: self._compounds(name) for wheel, name in _TYRES.items()}

    def set_tyres(self, tyres: dict[Wheel, Compound | None]) -> None:
        """Set the given wheels and leave the others as they are."""
        for wheel, compound in tyres.items():
            self._select_compound(_TYRES[wheel], compound)
        # Keep the item for the whole set in step when it is the same everywhere.
        compounds = set(tyres.values())
        if len(tyres) == len(Wheel) and len(compounds) == 1 and self._find(_ALL_TYRES):
            self._select_compound(_ALL_TYRES, compounds.pop())

    @property
    def repair_options(self) -> list[Repair | None]:
        """None is an option that is not recognized. Empty if there is no item."""
        if self._find(_DAMAGE) is None:
            return []
        return [_repair(text) for text in self._texts(_DAMAGE)]

    @property
    def repair(self) -> Repair:
        repair = self._chosen(_DAMAGE, self.repair_options)
        if repair is None:
            raise GameResponseError(f"{_DAMAGE} is set to an unknown option")
        return repair

    @repair.setter
    def repair(self, repair: Repair) -> None:
        options = self.repair_options
        if repair not in options:
            raise SettingUnavailableError(f"{_DAMAGE} has no {repair.value} option")
        self._select(_DAMAGE, options.index(repair))

    def _select_compound(self, name: str, compound: Compound | None) -> None:
        compounds = self._compounds(name)
        if compound is None:
            self._select(name, _NO_CHANGE)
        elif compound in compounds:
            self._select(name, compounds.index(compound))
        else:
            raise SettingUnavailableError(f"{name} has no {compound.value} option")

    def _compounds(self, name: str) -> list[Compound | None]:
        # None both for "no change" and for a compound that is not recognized.
        settings = self._settings(name)
        return [
            None if index == _NO_CHANGE else _compound(setting)
            for index, setting in enumerate(settings)
        ]

    def _find(self, name: str) -> dict[str, Any] | None:
        return next((item for item in self.raw if item.get("name") == name), None)

    def _item(self, name: str) -> dict[str, Any]:
        item = self._find(name)
        if item is None:
            raise SettingUnavailableError(f"{name} is not in the pit menu")
        return item

    def _current(self, name: str) -> int:
        current = self._item(name).get("currentSetting")
        if type(current) is not int or current < 0:
            raise GameResponseError(f"{name} has an invalid setting: {current!r}")
        return current

    def _select(self, name: str, index: int) -> None:
        self._item(name)["currentSetting"] = index

    def _settings(self, name: str) -> list[dict[str, Any]]:
        settings = self._item(name).get("settings")
        if (
            not isinstance(settings, list)
            or not settings
            or not all(isinstance(setting, dict) for setting in settings)
        ):
            raise GameResponseError(f"{name} has no valid list of settings")
        return settings

    def _texts(self, name: str) -> list[str]:
        return [str(setting.get("text", "")) for setting in self._settings(name)]

    def _chosen(self, name: str, options: list[_T]) -> _T:
        current = self._current(name)
        if current >= len(options):
            raise GameResponseError(f"{name} has an invalid setting: {current}")
        return options[current]


def _number(text: str) -> float:
    match = re.match(r"\s*(\d+(?:[.,]\d+)?)", text)
    if match is None:
        raise GameResponseError(f"Expected a number in the pit menu, got {text!r}")
    return float(match[1].replace(",", "."))


def _litres(text: str) -> float:
    # For example "80L/12 laps" or "21.1gal/12 laps".
    amount = _number(text)
    return amount * _LITRES_PER_GALLON if "gal" in text.lower() else amount


def _repair(text: str) -> Repair | None:
    # For example "Do Not Repair", "Repair Body" or "N/A".
    words = re.findall(r"[a-z]+", text.lower())
    found = {_REPAIR_WORDS[word] for word in words if word in _REPAIR_WORDS}
    return found.pop() if len(found) == 1 else None


def _compound(setting: dict[str, Any]) -> Compound | None:
    for field in ("type", "text"):
        words = re.findall(r"[a-z]+", str(setting.get(field, "")).lower())
        found = {_COMPOUND_WORDS[word] for word in words if word in _COMPOUND_WORDS}
        if len(found) == 1:
            return found.pop()
    return None
