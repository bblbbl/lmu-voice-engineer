import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from voice_engineer import self_test
from voice_engineer.speech.audio import Audio
from voice_engineer.speech.recognizer import Recognition, Word


class SelfTestTest(unittest.TestCase):
    def setUp(self):
        self.heard = "fuel to the finish"
        for name in ("Synthesizer", "Recognizer", "ensure_models", "sd.query_devices"):
            patcher = patch(f"voice_engineer.self_test.{name}")
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.Synthesizer.return_value.synthesize.return_value = Audio(
            bytes(44_100), 22_050
        )
        self.Recognizer.return_value.recognize.side_effect = self.recognize

    def recognize(self, audio):
        self.assertEqual(audio.sample_rate, 16_000)
        self.assertEqual(audio.duration, 1)
        return Recognition(tuple(Word(word, 1.0) for word in self.heard.split()))

    def test_passes(self):
        with self.assertLogs("voice_engineer.self_test") as logs:
            self_test.run("en")
        self.assertIn("passed", logs.output[-1])

    def test_command_is_not_recognized(self):
        self.heard = "energy eighty percent"
        with (
            self.assertLogs("voice_engineer.self_test"),
            self.assertRaises(self_test.SelfTestError),
        ):
            self_test.run("en")


if __name__ == "__main__":
    unittest.main()
