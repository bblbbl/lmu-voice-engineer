import unittest

from voice_engineer.commands import ChangeTyres, SetFuel, SetVirtualEnergy


class CommandsTest(unittest.TestCase):
    def test_virtual_energy_range(self):
        for percent in (0, 100):
            self.assertEqual(SetVirtualEnergy(percent).percent, percent)
        for percent in (-1, 101):
            with self.assertRaises(ValueError):
                SetVirtualEnergy(percent)

    def test_negative_fuel(self):
        with self.assertRaises(ValueError):
            SetFuel(-1)

    def test_tyre_change_needs_wheels(self):
        with self.assertRaises(ValueError):
            ChangeTyres(frozenset())


if __name__ == "__main__":
    unittest.main()
