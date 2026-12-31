"""The state of the race, read from the game's shared memory."""

import ctypes
import math
import sys
import warnings
from collections.abc import Callable
from dataclasses import dataclass

from ..commands import Compound, Wheel
from .client import GameResponseError

with warnings.catch_warnings():
    # On other systems Python 3.14+ warns that packed structs use the Windows
    # layout, which is exactly what is needed.
    warnings.simplefilter("ignore", DeprecationWarning)
    from .lmu_shared_memory.lmu_data import LMUConstants, LMUObjectOut

_SIZE = ctypes.sizeof(LMUObjectOut)
_FIRST_RACE_SESSION = 10
_NO_LAP_LIMIT = 100_000  # Timed races report a huge number of laps.
_READ_ATTEMPTS = 5
_COMPOUNDS = {
    0: Compound.SOFT,
    1: Compound.MEDIUM,
    2: Compound.HARD,
    3: Compound.WET,
}


@dataclass(frozen=True)
class Leader:
    lap_progress: float  # From 0 to 1.
    best_lap_time: float | None


@dataclass(frozen=True)
class Telemetry:
    """The player's car and the session at one moment. Times are in seconds."""

    session: tuple[int, str, str]  # Changes with the session, track or car.
    is_race: bool
    time: float  # Since the start of the session.

    completed_laps: int
    lap_start: float  # When the current lap began, on the same clock as `time`.
    lap_progress: float  # From 0 to 1.
    in_pits: bool

    fuel: float  # Litres.
    tank: float  # Litres.
    energy: float  # Percent. Means nothing for cars without virtual energy.

    tyres: dict[Wheel, Compound]  # What is fitted now.

    time_left: float | None  # None if the session has no time limit.
    total_laps: int | None  # None if the session has no lap limit.
    leader: Leader | None


class TelemetryReader:
    """`read_memory` returns a copy of the game's memory, None if it is absent."""

    def __init__(self, read_memory: Callable[[], bytes | None] | None = None) -> None:
        self._read_memory = read_memory or _read_game_memory

    def read(self) -> Telemetry | None:
        """Returns None if the game is closed or the player is not in a car.

        Raises GameResponseError if the memory cannot be read.
        """
        # The game may write while the memory is being copied. Two equal
        # readings in a row mean that the values have not been torn.
        previous = self._read_once()
        for _ in range(_READ_ATTEMPTS):
            current = self._read_once()
            if current == previous:
                return current
            previous = current
        raise GameResponseError("Telemetry keeps changing while it is being read")

    def _read_once(self) -> Telemetry | None:
        try:
            memory = self._read_memory()
        except OSError as error:
            raise GameResponseError(f"Cannot read telemetry: {error}") from error
        return None if memory is None else _parse(memory)


def _read_game_memory() -> bytes | None:
    if sys.platform != "win32":
        return None
    from .shared_memory import read_shared_memory

    return read_shared_memory(LMUConstants.LMU_SHARED_MEMORY_FILE, _SIZE)


def _parse(memory: bytes) -> Telemetry | None:
    data = LMUObjectOut.from_buffer_copy(memory)
    index = data.telemetry.playerVehicleIdx
    if not data.telemetry.playerHasVehicle or index >= len(data.telemetry.telemInfo):
        return None
    car = data.telemetry.telemInfo[index]

    info = data.scoring.scoringInfo
    count = max(0, min(info.mNumVehicles, len(data.scoring.vehScoringInfo)))
    vehicles = data.scoring.vehScoringInfo[:count]
    player = next((v for v in vehicles if v.mIsPlayer), None)
    if player is None or player.mID != car.mID:
        return None  # The two halves of the memory are out of step for now.
    leader = next((v for v in vehicles if v.mPlace == 1), None)

    try:
        # The game lists the wheels in the same order as Wheel.
        tyres = {
            wheel: _COMPOUNDS[data.mCompoundType]
            for wheel, data in zip(Wheel, car.mWheels, strict=True)
        }
    except KeyError as error:
        raise GameResponseError(f"Unknown tyre compound {error}") from error

    result = Telemetry(
        session=(
            info.mSession,
            info.mTrackName.decode("utf-8", "replace"),
            car.mVehicleName.decode("utf-8", "replace"),
        ),
        is_race=info.mSession >= _FIRST_RACE_SESSION,
        time=car.mElapsedTime,
        completed_laps=car.mLapNumber,
        lap_start=car.mLapStartET,
        lap_progress=_progress(player.mLapDist, info.mLapDist),
        in_pits=player.mInPits,
        fuel=car.mFuel,
        tank=car.mFuelCapacity,
        energy=car.mVirtualEnergy * 100,
        tyres=tyres,
        time_left=max(0.0, info.mEndET - info.mCurrentET) if info.mEndET > 0 else None,
        total_laps=info.mMaxLaps if 0 < info.mMaxLaps < _NO_LAP_LIMIT else None,
        leader=None
        if leader is None
        else Leader(
            _progress(leader.mLapDist, info.mLapDist),
            leader.mBestLapTime if leader.mBestLapTime > 0 else None,
        ),
    )
    numbers = (result.time, result.lap_start, result.fuel, result.tank, result.energy)
    if not all(math.isfinite(number) for number in numbers):
        raise GameResponseError("Telemetry contains invalid numbers")
    return result


def _progress(distance: float, lap_length: float) -> float:
    if not lap_length > 0:
        return 0.0
    return min(1.0, max(0.0, distance / lap_length))
