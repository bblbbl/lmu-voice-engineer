"""What came out of a command, independent of language.

The values are those read back from the game after the change.
"""

from dataclasses import dataclass
from enum import Enum, auto

from ..commands import Compound, Repair, Wheel


@dataclass(frozen=True)
class RefuelSet:
    energy: int | None  # Percent; None for cars without virtual energy.
    fuel_ratio: float | None
    litres: float


@dataclass(frozen=True)
class RefuelToFinishSet:
    refuel: RefuelSet
    laps: int  # Laps left after the stop.
    range_laps: float  # How many laps the car can do after the stop.

    @property
    def reaches_finish(self) -> bool:
        return self.range_laps >= self.laps


@dataclass(frozen=True)
class TyresSet:
    """All wheels, with None for those that will not be changed."""

    tyres: dict[Wheel, Compound | None]


@dataclass(frozen=True)
class RepairSet:
    repair: Repair


class Failure(Enum):
    GAME_UNAVAILABLE = auto()  # Closed or not responding.
    GAME_ERROR = auto()  # Answered with something unexpected.
    NOT_IN_CAR = auto()
    NOT_A_RACE = auto()
    NOT_ENOUGH_LAPS = auto()  # Consumption is not known yet.
    NOT_AVAILABLE = auto()  # This car or race does not offer the setting.
    REPAIR_NOT_OFFERED = auto()  # Perhaps there is no such damage.
    NOT_CONFIRMED = auto()  # The driver has to check the pit menu.


@dataclass(frozen=True)
class Failed:
    """Nothing was changed, unless the reason is NOT_CONFIRMED."""

    reason: Failure


Result = RefuelSet | RefuelToFinishSet | TyresSet | RepairSet | Failed
