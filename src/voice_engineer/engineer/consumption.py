"""Fuel and energy used per lap, measured from telemetry."""

import logging
from collections import deque
from dataclasses import dataclass
from statistics import fmean, median

from ..game.telemetry import Telemetry

AVERAGE_LAPS = 10
MIN_LAPS = 3

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Consumption:
    laps: int  # How many laps this is based on.
    fuel: float  # Litres per lap.
    energy: float  # Percent per lap; zero for cars without virtual energy.
    lap_time: float  # Seconds.


@dataclass(frozen=True)
class _Lap:
    fuel: float
    energy: float
    time: float


class ConsumptionTracker:
    """Averages the last laps. Call `update` several times a second.

    Every full lap counts, including those with a stop: whatever is added in
    the pits is left out of the consumption. The lap on which tracking begins is
    skipped, because its start was not seen.
    """

    def __init__(self) -> None:
        self._laps: deque[_Lap] = deque(maxlen=AVERAGE_LAPS)
        self._previous: Telemetry | None = None
        self._start: Telemetry | None = None  # None until a lap start is seen.
        self._added_fuel = 0.0
        self._added_energy = 0.0

    def update(self, now: Telemetry) -> None:
        before, self._previous = self._previous, now
        if before is None:
            return
        if (
            now.session != before.session
            or now.time < before.time
            or now.completed_laps < before.completed_laps
        ):
            self._laps.clear()
            self._start = None
            return

        if now.in_pits:
            self._added_fuel += max(0.0, now.fuel - before.fuel)
            self._added_energy += max(0.0, now.energy - before.energy)

        if now.completed_laps == before.completed_laps:
            return
        if self._start and now.completed_laps == self._start.completed_laps + 1:
            lap = _Lap(
                fuel=self._start.fuel + self._added_fuel - now.fuel,
                energy=self._start.energy + self._added_energy - now.energy,
                time=now.lap_start - self._start.lap_start,
            )
            self._laps.append(lap)
            _log.info(
                "Lap %d: %.2f l, %.2f%%, %.1f s",
                now.completed_laps,
                lap.fuel,
                lap.energy,
                lap.time,
            )
        self._start = now
        self._added_fuel = 0.0
        self._added_energy = 0.0

    def average(self) -> Consumption | None:
        """Returns None until there are `MIN_LAPS` full laps."""
        if len(self._laps) < MIN_LAPS:
            return None
        return Consumption(
            laps=len(self._laps),
            fuel=fmean(lap.fuel for lap in self._laps),
            energy=fmean(lap.energy for lap in self._laps),
            # Not the mean: a lap with a stop is a minute longer and would make
            # the race look shorter in laps, so the car would run out of fuel.
            lap_time=median(lap.time for lap in self._laps),
        )
