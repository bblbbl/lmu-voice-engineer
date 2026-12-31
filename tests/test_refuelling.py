import math
import unittest

from voice_engineer.engineer.refuelling import (
    laps_after_stop,
    laps_after_stop_timed,
    plan_energy,
    plan_fuel,
    time_to_flag,
)

RATIOS = [n / 100 for n in range(50, 121)]
CAPPED = [n / 100 for n in range(50, 77)]


class LapsTest(unittest.TestCase):
    def test_fixed_laps(self):
        self.assertEqual(laps_after_stop(30, 4), 25)
        self.assertEqual(laps_after_stop(30, 29), 0)
        self.assertEqual(laps_after_stop(30, 30), 0)

    def laps(self, time_left, leader_to_line, leader_lap, to_line, lap):
        flag = time_to_flag(time_left, leader_to_line, leader_lap)
        return laps_after_stop_timed(flag, to_line, lap)

    def test_we_are_the_leader(self):
        # Lines at 40, 140, ..., 940, 1040; the clock ends at 1000.
        self.assertEqual(self.laps(1000, 40, 100, 40, 100), 10)

    def test_rounding_errors_do_not_add_a_lap(self):
        for time_left in range(500, 1500, 7):
            expected = math.ceil((time_left - 33.3) / 97.1)
            self.assertEqual(self.laps(time_left, 33.3, 97.1, 33.3, 97.1), expected)

    def test_extra_lap_when_crossing_before_the_leader(self):
        # We cross just after the clock ends (1010), the leader only at 1090,
        # so we have to do one more lap than our own pace suggests.
        self.assertEqual(self.laps(1000, 90, 100, 10, 100), 11)

    def test_race_ends_on_this_lap(self):
        self.assertEqual(self.laps(20, 50, 100, 50, 100), 0)
        self.assertEqual(self.laps(0, 50, 100, 80, 110), 0)

    def test_lap_time_must_be_known(self):
        for lap_time in (0, -1, math.nan):
            with self.assertRaises(ValueError):
                self.laps(1000, 40, lap_time, 40, 100)
            with self.assertRaises(ValueError):
                self.laps(1000, 40, 100, 40, lap_time)


class EnergyPlanTest(unittest.TestCase):
    def test_free_ratio(self):
        plan = plan_energy(25, 2.6, 3.0, RATIOS, 110)
        self.assertEqual((plan.percent, plan.fuel_ratio), (78, 0.87))
        self.assertGreaterEqual(plan.range_laps, 26)

    def test_capped_ratio_takes_more_energy(self):
        plan = plan_energy(25, 2.6, 3.0, CAPPED, 110)
        self.assertEqual((plan.percent, plan.fuel_ratio), (89, 0.76))
        self.assertGreaterEqual(plan.range_laps, 26)

    def test_finish_out_of_reach(self):
        plan = plan_energy(40, 2.6, 3.0, CAPPED, 110)
        self.assertEqual((plan.percent, plan.fuel_ratio), (100, 0.76))
        self.assertAlmostEqual(plan.range_laps, 76 / 2.6)

    def test_tank_limits_range(self):
        plan = plan_energy(25, 2.6, 3.0, RATIOS, 52)
        self.assertAlmostEqual(plan.range_laps, 20)

    def test_plan_is_sufficient_and_not_excessive(self):
        for ratios in (RATIOS, CAPPED):
            for laps in range(0, 60):
                for fuel, energy in ((2.6, 3.0), (3.3, 2.9), (1.7, 3.1), (5.2, 7.7)):
                    plan = plan_energy(laps, fuel, energy, ratios, 200)
                    if plan.percent < 100:
                        self.assertGreaterEqual(plan.range_laps, laps + 1 - 1e-3)
                    less = plan.percent - 1
                    fewer = min(less / energy, less * plan.fuel_ratio / fuel)
                    self.assertLess(fewer, laps + 1)

    def test_consumption_must_be_known(self):
        for fuel, energy in ((0, 3.0), (2.6, 0), (math.nan, 3.0)):
            with self.assertRaises(ValueError):
                plan_energy(10, fuel, energy, RATIOS, 110)

    def test_no_ratios(self):
        with self.assertRaises(ValueError):
            plan_energy(10, 2.6, 3.0, [], 110)


class FuelPlanTest(unittest.TestCase):
    def test_rounds_up_to_an_option(self):
        plan = plan_fuel(10, 2.5, range(0, 76))
        self.assertEqual(plan.litres, 28)
        self.assertAlmostEqual(plan.range_laps, 11.2)

    def test_finish_out_of_reach(self):
        plan = plan_fuel(40, 2.5, range(0, 76))
        self.assertEqual((plan.litres, plan.range_laps), (75, 30))


if __name__ == "__main__":
    unittest.main()
