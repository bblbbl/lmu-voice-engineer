"""How much to refuel to reach the finish. Pure calculations, no game access.

The stop is assumed to be at the end of the current lap. If it comes later, the
car gets slightly more fuel than it needs.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

SPARE_LAPS = 1

# Keeps rounding errors from adding a whole lap or percent.
_EPSILON = 1e-6


def laps_after_stop(total_laps: int, completed_laps: int) -> int:
    """Laps left after the stop in a race of a fixed number of laps."""
    return max(0, total_laps - completed_laps - 1)


def time_to_flag(
    time_left: float, leader_time_to_line: float, leader_lap_time: float
) -> float:
    """Seconds until the end of a timed race.

    The race ends when the leader first crosses the line after the clock has run
    out. `leader_time_to_line` is how long the leader needs to finish their lap.
    """
    _require_positive(leader_lap_time=leader_lap_time)
    more_laps = _round_up((time_left - leader_time_to_line) / leader_lap_time)
    return leader_time_to_line + max(0, more_laps) * leader_lap_time


def laps_after_stop_timed(
    flag_in: float, time_to_line: float, lap_time: float
) -> int:
    """Laps left after the stop in a timed race.

    `flag_in` comes from `time_to_flag`; the other values are for our car. Time
    lost in the pits is ignored, which can only overestimate the laps.
    """
    _require_positive(lap_time=lap_time)
    return max(0, _round_up((flag_in - time_to_line) / lap_time))


@dataclass(frozen=True)
class EnergyPlan:
    """Pit settings for a car with virtual energy."""

    percent: int
    fuel_ratio: float  # Litres per percent of energy.
    range_laps: float  # How far the car gets after the stop.


@dataclass(frozen=True)
class FuelPlan:
    """Pit settings for a car without virtual energy."""

    litres: float
    range_laps: float


def plan_energy(
    laps: int,
    fuel_per_lap: float,
    energy_per_lap: float,
    fuel_ratios: Sequence[float],
    tank_litres: float,
) -> EnergyPlan:
    """Plan for `laps` after the stop plus the spare one.

    `energy_per_lap` is in percent and `fuel_ratios` are the values the game
    allows. If the finish is out of reach, returns the most the car can take:
    compare `range_laps` with `laps`.
    """
    _require_positive(
        fuel_per_lap=fuel_per_lap,
        energy_per_lap=energy_per_lap,
        tank_litres=tank_litres,
    )
    ratio = _smallest_sufficient(fuel_ratios, fuel_per_lap / energy_per_lap)
    _require_positive(fuel_ratio=ratio)
    planned = laps + SPARE_LAPS
    # With a capped ratio it takes extra energy to get enough fuel in.
    needed = planned * max(energy_per_lap, fuel_per_lap / ratio)
    percent = min(100, _round_up(needed))
    litres = min(percent * ratio, tank_litres)
    return EnergyPlan(
        percent, ratio, min(percent / energy_per_lap, litres / fuel_per_lap)
    )


def plan_fuel(
    laps: int, fuel_per_lap: float, fuel_options: Sequence[float]
) -> FuelPlan:
    """Like `plan_energy`; `fuel_options` are the litres the game allows."""
    _require_positive(fuel_per_lap=fuel_per_lap)
    needed = (laps + SPARE_LAPS) * fuel_per_lap
    litres = _smallest_sufficient(fuel_options, needed)
    return FuelPlan(litres, litres / fuel_per_lap)


def _smallest_sufficient(options: Sequence[float], needed: float) -> float:
    """The smallest option that covers the need, or else the largest one."""
    if not options:
        raise ValueError("The game offers no options")
    return min(
        (option for option in options if option >= needed - _EPSILON),
        default=max(options),
    )


def _round_up(value: float) -> int:
    return math.ceil(value - _EPSILON)


def _require_positive(**values: float) -> None:
    for name, value in values.items():
        if not (math.isfinite(value) and value > 0):
            raise ValueError(f"{name} must be positive, got {value}")
