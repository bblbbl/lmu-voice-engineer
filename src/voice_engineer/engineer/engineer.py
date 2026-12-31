"""Executes the driver's commands."""

import logging
import threading
import time
from collections.abc import Callable
from typing import Protocol

from ..commands import (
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
from ..game.client import ClientError, GameUnavailableError
from ..game.client import PitMenu as RawPitMenu
from ..game.pit_menu import PitMenu, SettingUnavailableError
from ..game.telemetry import Telemetry
from .consumption import Consumption, ConsumptionTracker
from .refuelling import (
    laps_after_stop,
    laps_after_stop_timed,
    plan_energy,
    plan_fuel,
    time_to_flag,
)
from .results import (
    Failed,
    Failure,
    RefuelSet,
    RefuelToFinishSet,
    RepairSet,
    Result,
    TyresSet,
)

# The game may need a moment before the menu shows the new values.
CONFIRM_ATTEMPTS = 5
CONFIRM_DELAY_SECONDS = 0.1

_log = logging.getLogger(__name__)


class PitMenuClient(Protocol):
    def get_pit_menu(self) -> RawPitMenu: ...
    def set_pit_menu(self, menu: RawPitMenu) -> None: ...


class Telemetries(Protocol):
    def read(self) -> Telemetry | None: ...


class _CommandFailed(Exception):
    def __init__(self, reason: Failure) -> None:
        super().__init__(reason)
        self.reason = reason


class Engineer:
    """`execute` and `poll` may be called from different threads."""

    def __init__(self, client: PitMenuClient, telemetry: Telemetries) -> None:
        self._client = client
        self._telemetry = telemetry
        self._tracker = ConsumptionTracker()
        self._tracker_lock = threading.Lock()

    def poll(self) -> bool:
        """Follow the race to learn the consumption. Call several times a second.

        Returns False if the game is closed or the driver is not in a car.
        """
        try:
            now = self._telemetry.read()
        except ClientError as error:
            _log.debug("Telemetry skipped: %s", error)
            return True  # The game is there, and the pit menu may still work.
        if now is None:
            return False
        with self._tracker_lock:
            self._tracker.update(now)
        return True

    def execute(self, command: Command) -> Result:
        """Change the pit menu. Blocks while talking to the game."""
        try:
            return self._execute(command)
        except _CommandFailed as error:
            return Failed(error.reason)
        except SettingUnavailableError as error:
            _log.info("%s: %s", command, error)
            return Failed(Failure.NOT_AVAILABLE)
        except GameUnavailableError as error:
            _log.warning("%s: %s", command, error)
            return Failed(Failure.GAME_UNAVAILABLE)
        except ClientError as error:
            _log.warning("%s: %s", command, error)
            return Failed(Failure.GAME_ERROR)

    def _execute(self, command: Command) -> Result:
        menu = self._read_menu()
        match command:
            case RefuelToFinish():
                return self._refuel_to_finish(menu)
            case SetVirtualEnergy(percent):
                menu.energy = percent
                return _refuel_result(self._apply(menu, _refuel_result))
            case SetFuel(litres):
                if menu.uses_energy:
                    raise _CommandFailed(Failure.NOT_AVAILABLE)
                options = menu.fuel_options
                menu.fuel = min(
                    (option for option in options if option >= litres),
                    default=max(options),
                )
                return _refuel_result(self._apply(menu, _refuel_result))
            case ChangeTyres(wheels, compound):
                if compound is None:
                    fitted = self._read_telemetry().tyres
                    menu.set_tyres({wheel: fitted[wheel] for wheel in wheels})
                else:
                    menu.set_tyres(dict.fromkeys(wheels, compound))
                return TyresSet(self._apply(menu, _tyres).tyres)
            case KeepTyres():
                menu.set_tyres(dict.fromkeys(Wheel, None))
                return TyresSet(self._apply(menu, _tyres).tyres)
            case SetRepair(repair):
                options = menu.repair_options
                if repair not in options:
                    _log.info("No %s repair among %s", repair.value, options)
                    raise _CommandFailed(Failure.REPAIR_NOT_OFFERED)
                menu.repair = repair
                return RepairSet(self._apply(menu, _repair).repair)

    def _refuel_to_finish(self, menu: PitMenu) -> RefuelToFinishSet:
        now = self._read_telemetry()
        with self._tracker_lock:
            used = self._tracker.average()
        if not now.is_race:
            raise _CommandFailed(Failure.NOT_A_RACE)
        if (
            used is None
            or min(used.fuel, used.lap_time, now.tank) <= 0
            or (menu.uses_energy and used.energy <= 0)
        ):
            raise _CommandFailed(Failure.NOT_ENOUGH_LAPS)

        laps = _laps_after_stop(now, used)
        if menu.uses_energy:
            plan = plan_energy(
                laps, used.fuel, used.energy, menu.fuel_ratios, now.tank
            )
            menu.energy = plan.percent
            menu.fuel_ratio = plan.fuel_ratio
        else:
            plan = plan_fuel(laps, used.fuel, menu.fuel_options)
            menu.fuel = plan.litres
        _log.info("Refuel to finish: %s laps, %s, %s", laps, used, plan)
        confirmed = self._apply(menu, _refuel_result)
        return RefuelToFinishSet(_refuel_result(confirmed), laps, plan.range_laps)

    def _read_menu(self) -> PitMenu:
        raw = self._client.get_pit_menu()
        if not raw:
            raise _CommandFailed(Failure.NOT_IN_CAR)
        return PitMenu(raw)

    def _read_telemetry(self) -> Telemetry:
        now = self._telemetry.read()
        if now is None:
            raise _CommandFailed(Failure.NOT_IN_CAR)
        return now

    def _apply(self, menu: PitMenu, relevant: Callable[[PitMenu], object]) -> PitMenu:
        """Send the menu and return what the game shows afterwards.

        `relevant` picks the values that must match what was sent.
        """
        wanted = relevant(menu)
        try:
            self._client.set_pit_menu(menu.raw)
        except ClientError as error:
            # The change may have been applied all the same, so go on and look.
            _log.warning("Sending the pit menu failed: %s", error)
        for attempt in range(CONFIRM_ATTEMPTS):
            if attempt:
                time.sleep(CONFIRM_DELAY_SECONDS)
            try:
                actual = PitMenu(self._client.get_pit_menu())
                shown = relevant(actual)
                if shown == wanted:
                    return actual
                _log.info("The pit menu shows %s instead of %s", shown, wanted)
            except ClientError as error:
                _log.warning("Reading the pit menu back failed: %s", error)
                break
        raise _CommandFailed(Failure.NOT_CONFIRMED)


def _tyres(menu: PitMenu) -> dict[Wheel, Compound | None]:
    return menu.tyres


def _repair(menu: PitMenu) -> Repair:
    return menu.repair


def _refuel_result(menu: PitMenu) -> RefuelSet:
    if menu.uses_energy:
        return RefuelSet(menu.energy, menu.fuel_ratio, menu.energy * menu.fuel_ratio)
    return RefuelSet(None, None, menu.fuel)


def _laps_after_stop(now: Telemetry, used: Consumption) -> int:
    limits = []
    if now.total_laps is not None:
        limits.append(laps_after_stop(now.total_laps, now.completed_laps))
    if now.time_left is not None:
        leader_progress, leader_lap = now.lap_progress, used.lap_time
        if now.leader is not None and now.leader.best_lap_time is not None:
            leader_progress = now.leader.lap_progress
            leader_lap = now.leader.best_lap_time
        flag_in = time_to_flag(
            now.time_left, (1 - leader_progress) * leader_lap, leader_lap
        )
        limits.append(
            laps_after_stop_timed(
                flag_in, (1 - now.lap_progress) * used.lap_time, used.lap_time
            )
        )
    if not limits:
        raise _CommandFailed(Failure.NOT_A_RACE)
    return min(limits)
