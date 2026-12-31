import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from test_engineer import FakeGame, energy_menu, fuel_menu

from voice_engineer.diagnostics import collect, save
from voice_engineer.game.client import GameUnavailableError


class DiagnosticsTest(unittest.TestCase):
    def report(self, game):
        """Collect a report and read it back from the file."""
        with tempfile.TemporaryDirectory() as folder:
            now = datetime(2027, 1, 2, 3, 4, 5)
            path = save(collect(game, game), Path(folder) / "new", now)
            self.assertEqual(path.name, "diagnostics-20270102-030405.json")
            return json.loads(path.read_text("utf-8"))

    def test_car_with_energy(self):
        game = FakeGame(energy_menu())
        report = self.report(game)
        self.assertEqual(report["pit_menu"], energy_menu())
        self.assertEqual(report["understood"]["energy"], 50)
        self.assertEqual(report["understood"]["fuel_ratios"][-1], 0.76)
        self.assertEqual(
            report["understood"]["tyre_options"]["front_left"], [None, "medium", "wet"]
        )
        self.assertEqual(report["telemetry"]["tyres"]["rear_right"], "medium")
        self.assertEqual(game.sent, 0)

    def test_car_without_energy(self):
        report = self.report(FakeGame(fuel_menu()))
        self.assertEqual(report["understood"]["fuel"], 11.0)

    def test_one_failure_does_not_hide_the_rest(self):
        menu = energy_menu()
        menu[2]["settings"] = "surprise"
        understood = self.report(FakeGame(menu))["understood"]
        self.assertIn("FUEL RATIO:", understood["fuel_ratios"]["error"])
        self.assertEqual(understood["energy"], 50)

    def test_game_closed(self):
        game = FakeGame([])
        game.get_error = GameUnavailableError("closed")
        game.state = None
        report = self.report(game)
        self.assertIn("closed", report["pit_menu"]["error"])
        self.assertIsNone(report["understood"])
        self.assertIsNone(report["telemetry"])


if __name__ == "__main__":
    unittest.main()
