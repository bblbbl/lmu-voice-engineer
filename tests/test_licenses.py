import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]


class LicensesTest(unittest.TestCase):
    def test_every_dependency_has_a_license_text(self):
        """If it fails for a new dependency, see packaging/collect_licenses.py."""
        spec = importlib.util.spec_from_file_location(
            "collect_licenses", ROOT / "packaging" / "collect_licenses.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        text = module.collect()
        for name in ("Python", "vosk", "PySide6_Essentials", "piper-tts", "PortAudio"):
            self.assertIn(name, text)


if __name__ == "__main__":
    unittest.main()
