"""Commands the driver can give, independent of language and of the game API."""

from dataclasses import dataclass
from enum import Enum


class Wheel(Enum):
    FRONT_LEFT = "front_left"
    FRONT_RIGHT = "front_right"
    REAR_LEFT = "rear_left"
    REAR_RIGHT = "rear_right"


ALL_WHEELS = frozenset(Wheel)
FRONT_WHEELS = frozenset({Wheel.FRONT_LEFT, Wheel.FRONT_RIGHT})
REAR_WHEELS = frozenset({Wheel.REAR_LEFT, Wheel.REAR_RIGHT})
LEFT_WHEELS = frozenset({Wheel.FRONT_LEFT, Wheel.REAR_LEFT})
RIGHT_WHEELS = frozenset({Wheel.FRONT_RIGHT, Wheel.REAR_RIGHT})


class Compound(Enum):
    """Most classes have only medium and wet; hypercars have all of these."""

    SOFT = "soft"
    MEDIUM = "medium"
    HARD = "hard"
    WET = "wet"


class Repair(Enum):
    NONE = "none"
    BODY = "body"
    ALL = "all"


@dataclass(frozen=True)
class RefuelToFinish:
    """Take enough fuel, and virtual energy if used, to finish with a spare lap."""


@dataclass(frozen=True)
class SetVirtualEnergy:
    """Set the virtual energy the car will have after the stop, in percent."""

    percent: int

    def __post_init__(self) -> None:
        if not 0 <= self.percent <= 100:
            raise ValueError(f"Virtual energy out of range: {self.percent}")


@dataclass(frozen=True)
class SetFuel:
    """Set the fuel after the stop, for cars without virtual energy."""

    litres: int

    def __post_init__(self) -> None:
        if self.litres < 0:
            raise ValueError(f"Fuel out of range: {self.litres}")


@dataclass(frozen=True)
class ChangeTyres:
    """Change the tyres on these wheels and leave the others as they are."""

    wheels: frozenset[Wheel] = ALL_WHEELS
    compound: Compound | None = None  # None means the compound fitted now.

    def __post_init__(self) -> None:
        if not self.wheels:
            raise ValueError("No wheels to change")


@dataclass(frozen=True)
class KeepTyres:
    """Do not change any tyres."""


@dataclass(frozen=True)
class SetRepair:
    """Choose what is repaired during the stop."""

    repair: Repair


Command = (
    RefuelToFinish | SetVirtualEnergy | SetFuel | ChangeTyres | KeepTyres | SetRepair
)
