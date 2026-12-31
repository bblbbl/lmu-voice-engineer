import unittest
from dataclasses import replace

from voice_engineer.engineer.consumption import ConsumptionTracker
from voice_engineer.game.telemetry import Telemetry

STEPS = 10


class ConsumptionTrackerTest(unittest.TestCase):
    def setUp(self):
        self.tracker = ConsumptionTracker()
        self.now = Telemetry(
            session=(10, "Track", "Car"),
            is_race=True,
            time=0.0,
            completed_laps=0,
            lap_start=0.0,
            lap_progress=0.0,
            in_pits=False,
            fuel=100.0,
            tank=110.0,
            energy=100.0,
            tyres={},
            time_left=3600.0,
            total_laps=None,
            leader=None,
        )

    def step(self, **changes):
        self.now = replace(self.now, **changes)
        self.tracker.update(self.now)

    def drive_lap(self, fuel=2.0, energy=3.0, time=100.0):
        for _ in range(STEPS):
            self.step(
                time=self.now.time + time / STEPS,
                fuel=self.now.fuel - fuel / STEPS,
                energy=self.now.energy - energy / STEPS,
            )
        self.step(
            completed_laps=self.now.completed_laps + 1, lap_start=self.now.time
        )

    def assert_average(self, laps, fuel, energy, lap_time):
        average = self.tracker.average()
        self.assertEqual(average.laps, laps)
        self.assertAlmostEqual(average.fuel, fuel)
        self.assertAlmostEqual(average.energy, energy)
        self.assertAlmostEqual(average.lap_time, lap_time)

    def test_needs_three_full_laps_after_the_first(self):
        self.assertIsNone(self.tracker.average())
        for _ in range(3):
            self.drive_lap()
            self.assertIsNone(self.tracker.average())
        self.drive_lap()
        self.assert_average(3, 2.0, 3.0, 100.0)

    def test_averages_last_ten_laps(self):
        for _ in range(6):
            self.drive_lap(fuel=9.0, energy=9.0)
        for _ in range(5):
            self.drive_lap(fuel=2.0, energy=3.0)
        for _ in range(5):
            self.drive_lap(fuel=3.0, energy=4.0)
        self.assert_average(10, 2.5, 3.5, 100.0)

    def test_stop_does_not_distort_consumption_or_lap_time(self):
        for _ in range(4):
            self.drive_lap()
        self.step(in_pits=True)
        for _ in range(20):
            self.step(
                time=self.now.time + 3,
                fuel=self.now.fuel + 1.5,
                energy=self.now.energy + 0.5,
            )
        self.step(in_pits=False)
        self.drive_lap()
        self.assert_average(4, 2.0, 3.0, 100.0)

    def test_energy_recovered_on_track_counts(self):
        for _ in range(4):
            self.step(energy=self.now.energy - 1.0)
            self.step(energy=self.now.energy + 1.0)
            self.drive_lap()
        self.assert_average(3, 2.0, 3.0, 100.0)

    def test_starts_over_when_the_race_changes(self):
        for change in (
            {"session": (11, "Track", "Car")},
            {"time": 0.0},
            {"completed_laps": 0},
        ):
            with self.subTest(change=change):
                self.setUp()
                for _ in range(5):
                    self.drive_lap()
                self.assertIsNotNone(self.tracker.average())
                self.step(**change)
                self.assertIsNone(self.tracker.average())

    def test_missed_lap_is_skipped(self):
        for _ in range(4):
            self.drive_lap()
        self.step(completed_laps=self.now.completed_laps + 2, fuel=50.0)
        self.drive_lap()
        self.assert_average(4, 2.0, 3.0, 100.0)


if __name__ == "__main__":
    unittest.main()
