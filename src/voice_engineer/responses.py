"""Turns results into phrases to be spoken or shown."""

import math

from .commands import (
    ALL_WHEELS,
    FRONT_WHEELS,
    LEFT_WHEELS,
    REAR_WHEELS,
    RIGHT_WHEELS,
    Compound,
    Wheel,
)
from .engineer.refuelling import SPARE_LAPS
from .engineer.results import (
    Failed,
    RefuelSet,
    RefuelToFinishSet,
    RepairSet,
    Result,
    TyresSet,
)
from .locales import Locale

_WHEEL_SETS = {
    ALL_WHEELS: "all",
    FRONT_WHEELS: "front",
    REAR_WHEELS: "rear",
    LEFT_WHEELS: "left",
    RIGHT_WHEELS: "right",
}


class Responder:
    def __init__(self, locale: Locale, written: bool = False) -> None:
        self._locale = locale
        self._decimal_separator = (
            locale.written_decimal_separator if written else locale.decimal_separator
        )

    def not_understood(self) -> str:
        return self._locale.failures["not_understood"]

    def microphone_failed(self) -> str:
        return self._locale.failures["microphone_failed"]

    def describe(self, result: Result) -> str:
        match result:
            case Failed(reason):
                return self._locale.failures[reason.name.lower()]
            case TyresSet(tyres):
                return self._tyres(tyres)
            case RepairSet(repair):
                return self._locale.repairs[repair.value]
            case RefuelSet():
                return self._refuel(result)
            case RefuelToFinishSet():
                return self._finish(result)

    def _refuel(self, refuel: RefuelSet) -> str:
        litres = self._count("litres", round(refuel.litres))
        if refuel.energy is None or refuel.fuel_ratio is None:
            return self._locale.responses["fuel"].format(litres=litres)
        ratio = f"{refuel.fuel_ratio:.2f}"
        return self._locale.responses["energy"].format(
            percent=self._count("percent", refuel.energy),
            ratio=ratio.replace(".", self._decimal_separator),
            litres=litres,
        )

    def _finish(self, result: RefuelToFinishSet) -> str:
        # Kept short for the race: the fuel ratio is left out, because the
        # litres already follow from it.
        amount = self._count("litres", round(result.refuel.litres))
        if result.refuel.energy is not None:
            amount = f"{self._count('percent', result.refuel.energy)}, {amount}"
        # The tolerance hides rounding errors in the range.
        spare = result.range_laps - result.laps + 1e-6
        if spare < 0:
            key = "finish_short"
        elif spare < SPARE_LAPS:
            key = "finish_tight"
        else:
            key = "finish"
        return self._locale.responses[key].format(
            amount=amount,
            laps=result.laps,
            range=self._count("laps", math.floor(result.range_laps + 1e-6)),
        )

    def _tyres(self, tyres: dict[Wheel, Compound | None]) -> str:
        groups: dict[Compound, set[Wheel]] = {}
        for wheel, compound in tyres.items():
            if compound is not None:
                groups.setdefault(compound, set()).add(wheel)
        if not groups:
            return self._locale.responses["tyres_keep"]
        return self._locale.responses["tyres"].format(
            groups=", ".join(
                self._locale.responses["tyre_group"].format(
                    wheels=self._wheels(frozenset(wheels)),
                    compound=self._locale.compounds[compound.value],
                )
                for compound, wheels in groups.items()
            )
        )

    def _wheels(self, wheels: frozenset[Wheel]) -> str:
        names = self._locale.wheels
        if wheels in _WHEEL_SETS:
            return names[_WHEEL_SETS[wheels]]
        return names["separator"].join(
            names[wheel.value] for wheel in Wheel if wheel in wheels
        )

    def _count(self, unit: str, number: int) -> str:
        form = _PLURAL_RULES[self._locale.plural_rule](number)
        return f"{number} {self._locale.units[unit][form]}"


def _english_plural(number: int) -> int:
    return 0 if number == 1 else 1


def _russian_plural(number: int) -> int:
    if number % 10 == 1 and number % 100 != 11:
        return 0
    if number % 10 in (2, 3, 4) and number % 100 not in (12, 13, 14):
        return 1
    return 2


_PLURAL_RULES = {"english": _english_plural, "russian": _russian_plural}
