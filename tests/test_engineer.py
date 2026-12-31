import copy
import unittest
from dataclasses import replace
from unittest.mock import patch

from voice_engineer.commands import (
    LEFT_WHEELS,
    ChangeTyres,
    Compound,
    KeepTyres,
    RefuelToFinish,
    Repair,
    SetFuel,
    SetRepair,
    SetVirtualEnergy,
    Wheel,
)
from voice_engineer.engineer.engineer import Engineer
from voice_engineer.engineer.results import (
    Failed,
    Failure,
    RefuelSet,
    RepairSet,
    TyresSet,
)
from voice_engineer.game.client import GameResponseError, GameUnavailableError
from voice_engineer.game.telemetry import Leader, Telemetry

MEDIUM, HARD, WET = Compound.MEDIUM, Compound.HARD, Compound.WET


def item(name, current, texts, **extra):
    return {
        "name": name,
        "currentSetting": current,
        "settings": [{"text": text} for text in texts],
        **extra,
    }


def tyre_item(name):
    result = item(name, 0, ["No Change", "New", "New"])
    result["settings"][1]["type"] = "Medium"
    result["settings"][2]["type"] = "Wet"
    return result


def tyre_items():
    return [tyre_item(f"{name}") for name in (
        "TIRES:", "FL TIRE:", "FR TIRE:", "RL TIRE:", "RR TIRE:"
    )]


# Built from the notes in CLAUDE.md, not recorded from a running game.
def energy_menu(max_ratio=76):
    return [
        item("DRIVER:", 0, ["Someone"], unknown=[1, 2]),
        item("VIRTUAL ENERGY:", 50, [f"{n}%" for n in range(101)]),
        item("FUEL RATIO:", 3, [f"{n / 100:.2f}" for n in range(50, max_ratio + 1)]),
        *tyre_items(),
    ]


def fuel_menu(unit="L"):
    return [
        item("FUEL:", 10, [f"{n}{unit}/{n // 3} laps" for n in range(1, 76)]),
        *tyre_items(),
    ]


class FakeGame:
    """Both the pit menu client and the telemetry reader."""

    def __init__(self, menu):
        self.menu = menu
        self.sent = 0
        self.ignore_changes = False
        self.lag = 0
        self.get_error = None
        self.set_error = None
        self.old = None
        self.state = Telemetry(
            session=(10, "Track", "Car"),
            is_race=True,
            time=0.0,
            completed_laps=0,
            lap_start=0.0,
            lap_progress=0.0,
            in_pits=False,
            fuel=110.0,
            tank=110.0,
            energy=100.0,
            tyres=dict.fromkeys(Wheel, MEDIUM),
            time_left=None,
            total_laps=30,
            leader=None,
        )

    def get_pit_menu(self):
        if self.get_error:
            raise self.get_error
        if self.old and self.lag:
            self.lag -= 1
            return copy.deepcopy(self.old)
        return copy.deepcopy(self.menu)

    def set_pit_menu(self, menu):
        self.sent += 1
        self.old = self.menu
        if not self.ignore_changes:
            self.menu = copy.deepcopy(menu)
        if self.set_error:
            raise self.set_error

    def read(self):
        return self.state

    def setting(self, name):
        return next(i["currentSetting"] for i in self.menu if i["name"] == name)


class EngineerTest(unittest.TestCase):
    def setUp(self):
        self.use(energy_menu())
        patcher = patch("voice_engineer.engineer.engineer.time.sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def use(self, menu):
        self.game = FakeGame(menu)
        self.engineer = Engineer(self.game, self.game)

    def drive(self, laps=4, fuel=2.6, energy=3.0, lap_time=100.0):
        self.engineer.poll()
        for _ in range(laps):
            state = self.game.state
            self.game.state = replace(
                state,
                time=state.time + lap_time,
                lap_start=state.time + lap_time,
                completed_laps=state.completed_laps + 1,
                fuel=state.fuel - fuel,
                energy=state.energy - energy,
            )
            self.engineer.poll()

    def assert_failed(self, command, reason, sent=0):
        self.assertEqual(self.engineer.execute(command), Failed(reason))
        self.assertEqual(self.game.sent, sent)

    # Refuelling to the finish

    def test_refuel_to_finish_with_capped_ratio(self):
        self.drive()
        result = self.engineer.execute(RefuelToFinish())
        self.assertEqual(result.laps, 25)
        self.assertEqual((result.refuel.energy, result.refuel.fuel_ratio), (89, 0.76))
        self.assertAlmostEqual(result.refuel.litres, 67.64)
        self.assertTrue(result.reaches_finish)
        self.assertEqual(self.game.setting("VIRTUAL ENERGY:"), 89)
        self.assertEqual(self.game.setting("FUEL RATIO:"), 26)

    def test_refuel_to_finish_out_of_reach(self):
        self.game.state = replace(self.game.state, total_laps=60)
        self.drive()
        result = self.engineer.execute(RefuelToFinish())
        self.assertEqual((result.laps, result.refuel.energy), (55, 100))
        self.assertFalse(result.reaches_finish)
        self.assertAlmostEqual(result.range_laps, 76 / 2.6)

    def test_refuel_to_finish_without_energy(self):
        self.use(fuel_menu())
        self.drive(energy=0.0)
        result = self.engineer.execute(RefuelToFinish())
        self.assertEqual(result.refuel, RefuelSet(None, None, 68.0))
        self.assertEqual(result.laps, 25)
        self.assertAlmostEqual(result.range_laps, 68 / 2.6)

    def test_timed_race(self):
        self.game.state = replace(
            self.game.state, total_laps=None, time_left=1000.0
        )
        self.drive()
        # We are at the line and the leader is 10 s past it on 90 s laps: the
        # flag falls in 1070 s, so 11 laps in all and 10 after the stop.
        self.game.state = replace(self.game.state, leader=Leader(1 / 9, 90.0))
        self.assertEqual(self.engineer.execute(RefuelToFinish()).laps, 10)
        self.game.state = replace(self.game.state, leader=Leader(0.5, None))
        self.assertEqual(self.engineer.execute(RefuelToFinish()).laps, 9)

    def test_whichever_limit_comes_first(self):
        self.game.state = replace(self.game.state, time_left=1000.0)
        self.drive()
        self.assertEqual(self.engineer.execute(RefuelToFinish()).laps, 9)

    def test_refuel_to_finish_needs_data(self):
        self.drive(laps=3)
        self.assert_failed(RefuelToFinish(), Failure.NOT_ENOUGH_LAPS)

    def test_refuel_to_finish_with_consumption_switched_off(self):
        self.drive(fuel=0.0, energy=0.0)
        self.assert_failed(RefuelToFinish(), Failure.NOT_ENOUGH_LAPS)

    def test_refuel_to_finish_outside_a_race(self):
        self.drive()
        race = self.game.state
        self.game.state = replace(race, is_race=False)
        self.assert_failed(RefuelToFinish(), Failure.NOT_A_RACE)
        self.game.state = replace(race, total_laps=None)
        self.assert_failed(RefuelToFinish(), Failure.NOT_A_RACE)
        self.game.state = None
        self.assert_failed(RefuelToFinish(), Failure.NOT_IN_CAR)

    # Values given by the driver

    def test_set_energy(self):
        result = self.engineer.execute(SetVirtualEnergy(80))
        self.assertEqual((result.energy, result.fuel_ratio), (80, 0.53))
        self.assertAlmostEqual(result.litres, 42.4)

    def test_only_the_requested_setting_changes(self):
        before = copy.deepcopy(self.game.menu)
        self.engineer.execute(SetVirtualEnergy(80))
        before[1]["currentSetting"] = 80
        self.assertEqual(self.game.menu, before)

    def test_set_fuel(self):
        self.use(fuel_menu())
        for litres, actual in ((40, 40.0), (0, 1.0), (500, 75.0)):
            self.assertEqual(
                self.engineer.execute(SetFuel(litres)), RefuelSet(None, None, actual)
            )

    def test_set_fuel_in_gallons(self):
        self.use(fuel_menu("gal"))
        result = self.engineer.execute(SetFuel(40))
        self.assertAlmostEqual(result.litres, 11 * 3.785411784)

    def test_wrong_kind_of_refuelling(self):
        self.assert_failed(SetFuel(40), Failure.NOT_AVAILABLE)
        self.use(fuel_menu())
        self.assert_failed(SetVirtualEnergy(80), Failure.NOT_AVAILABLE)

    # Tyres

    def test_change_all_tyres(self):
        self.assertEqual(
            self.engineer.execute(ChangeTyres(compound=WET)),
            TyresSet(dict.fromkeys(Wheel, WET)),
        )
        self.assertEqual(self.game.setting("TIRES:"), 2)

    def test_change_some_tyres_to_what_is_fitted(self):
        result = self.engineer.execute(ChangeTyres(LEFT_WHEELS))
        self.assertEqual(
            result,
            TyresSet(
                {
                    Wheel.FRONT_LEFT: MEDIUM,
                    Wheel.FRONT_RIGHT: None,
                    Wheel.REAR_LEFT: MEDIUM,
                    Wheel.REAR_RIGHT: None,
                }
            ),
        )
        self.assertEqual(self.game.setting("TIRES:"), 0)

    def test_keep_tyres(self):
        self.engineer.execute(ChangeTyres(compound=WET))
        self.assertEqual(
            self.engineer.execute(KeepTyres()), TyresSet(dict.fromkeys(Wheel, None))
        )

    def test_compound_not_offered(self):
        self.assert_failed(ChangeTyres(compound=HARD), Failure.NOT_AVAILABLE)

    def test_unknown_compound_is_not_reported_as_no_change(self):
        for tyre in self.game.menu[3:]:
            tyre["settings"].append({"text": "New", "type": "Mystery"})
        self.game.menu[4]["currentSetting"] = 3
        self.assert_failed(ChangeTyres(LEFT_WHEELS - {Wheel.FRONT_LEFT}, WET),
                           Failure.GAME_ERROR)

    # The game misbehaves

    def test_game_closed(self):
        self.game.get_error = GameUnavailableError("closed")
        self.assert_failed(KeepTyres(), Failure.GAME_UNAVAILABLE)

    def test_broken_menu(self):
        self.game.get_error = GameResponseError("500")
        self.assert_failed(KeepTyres(), Failure.GAME_ERROR)
        for change in (
            {"settings": None},
            {"settings": []},
            {"settings": [{"text": "none"}]},
            {"currentSetting": None},
            {"currentSetting": 99},
        ):
            with self.subTest(change=change):
                menu = energy_menu()
                menu[2].update(change)
                self.use(menu)
                self.assert_failed(SetVirtualEnergy(80), Failure.GAME_ERROR)

    def test_empty_menu(self):
        self.use([])
        self.assert_failed(KeepTyres(), Failure.NOT_IN_CAR)

    def test_change_ignored_by_the_game(self):
        self.game.ignore_changes = True
        self.assert_failed(SetVirtualEnergy(80), Failure.NOT_CONFIRMED, sent=1)

    def test_change_shown_with_a_delay(self):
        self.game.lag = 3
        self.game.old = None
        self.assertEqual(self.engineer.execute(SetVirtualEnergy(80)).energy, 80)

    def test_applied_despite_an_error(self):
        self.game.set_error = GameUnavailableError("timeout")
        self.assertEqual(self.engineer.execute(SetVirtualEnergy(80)).energy, 80)

    # Repairs

    def use_damage(self, *texts, current=0):
        self.use([*energy_menu(), item("DAMAGE:", current, texts)])

    def test_repair(self):
        texts = ("Do Not Repair", "Repair Body", "Repair All")
        for index, repair in enumerate(Repair):
            with self.subTest(repair):
                self.use_damage(*texts, current=(index + 1) % 3)
                before = [i for i in self.game.menu if i["name"] != "DAMAGE:"]
                result = self.engineer.execute(SetRepair(repair))
                self.assertEqual(result, RepairSet(repair))
                self.assertEqual(self.game.setting("DAMAGE:"), index)
                after = [i for i in self.game.menu if i["name"] != "DAMAGE:"]
                self.assertEqual(after, before)

    def test_repair_is_found_by_its_label(self):
        self.use_damage("Repair All", "Repair Body", "Do Not Repair")
        self.engineer.execute(SetRepair(Repair.NONE))
        self.assertEqual(self.game.setting("DAMAGE:"), 2)

    def test_repair_that_is_not_offered(self):
        command = SetRepair(Repair.BODY)
        self.assert_failed(command, Failure.REPAIR_NOT_OFFERED)  # No such item.
        for texts in (("N/A",), ("Do Not Repair", "Repair All")):
            with self.subTest(texts):
                self.use_damage(*texts)
                self.assert_failed(command, Failure.REPAIR_NOT_OFFERED)

    def test_repair_is_not_confirmed(self):
        self.use_damage("Do Not Repair", "Repair All")
        self.game.ignore_changes = True
        self.assert_failed(SetRepair(Repair.ALL), Failure.NOT_CONFIRMED, sent=1)

    def test_poll_survives_bad_telemetry(self):
        def fail():
            raise GameResponseError("torn")

        self.game.read = fail
        self.assertTrue(self.engineer.poll())

    def test_poll_tells_whether_the_driver_is_in_a_car(self):
        self.assertTrue(self.engineer.poll())
        self.game.read = lambda: None
        self.assertFalse(self.engineer.poll())


if __name__ == "__main__":
    unittest.main()
