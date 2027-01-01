import queue
import threading
import time
import unittest
from unittest.mock import patch

from voice_engineer.assistant import Assistant
from voice_engineer.config import Config
from voice_engineer.input import InputUnavailableError
from voice_engineer.input.bindings import KeyboardBinding
from voice_engineer.speech.audio import ModelError

OLD = KeyboardBinding("f13")
NEW = KeyboardBinding("f14")


class FakeDevices:
    """One keyboard, however many times it is opened."""

    def __init__(self):
        self.held = set()
        self.opened = 0
        self.error = None

    def open(self):
        if self.error:
            raise self.error
        self.opened += 1
        return self

    def is_pressed(self, binding):
        return binding in self.held

    def all_pressed(self):
        return set(self.held)

    def close(self):
        self.opened -= 1


class FakeApp:
    def __init__(self, language, engineer, events):
        self.language = language
        self.engineer = engineer
        self.events = events

    def start(self):
        self.events.put(("start", self.language))

    def stop(self):
        self.events.put(("stop", self.language))

    def set_audio(self, microphone, speaker):
        self.events.put(("audio", microphone, speaker))

    def on_press(self):
        self.events.put(("press", self.language))

    def on_release(self):
        self.events.put(("release", self.language))


class AssistantTest(unittest.TestCase):
    def setUp(self):
        self.devices = FakeDevices()
        self.events = queue.Queue()
        self.engineers = []
        self.load_error = None
        self.saved = []
        self.config = Config(OLD, "ru")
        self.engineer = object()
        self.assistant = Assistant(
            self.config,
            lambda config: self.saved.append((config.push_to_talk, config.language)),
            engineer=self.engineer,
            create_app=self.create_app,
            open_devices=self.devices.open,
        )
        self.addCleanup(self.assistant.stop)

    def create_app(self, config, language, engineer, on_status, on_progress):
        if self.load_error:
            raise self.load_error
        self.engineers.append(engineer)
        return FakeApp(language, engineer, self.events)

    def expect(self, *events):
        for event in events:
            self.assertEqual(self.events.get(timeout=2), event)

    def press(self, key, language):
        time.sleep(0.05)  # Push-to-talk has to see the button released first.
        self.devices.held = {key}
        self.expect(("press", language))
        self.devices.held = set()
        self.expect(("release", language))

    def test_start_and_stop(self):
        self.assistant.start()
        self.expect(("start", "ru"))
        self.press(OLD, "ru")
        self.assistant.stop()
        self.expect(("stop", "ru"))
        self.assertEqual(self.devices.opened, 0)

    def test_change_language(self):
        self.assistant.start()
        self.assistant.set_language("en")
        self.expect(("start", "ru"), ("stop", "ru"), ("start", "en"))
        self.press(OLD, "en")
        self.assertEqual(self.saved, [(OLD, "en")])
        # The consumption measured so far is kept.
        self.assertEqual(self.engineers, [self.engineer] * 2)

    def test_old_language_stays_if_the_new_one_cannot_be_loaded(self):
        self.assistant.start()
        self.expect(("start", "ru"))
        self.load_error = ModelError("no internet")
        with self.assertRaises(ModelError):
            self.assistant.set_language("en")
        self.press(OLD, "ru")
        self.assertEqual(self.config.language, "ru")
        self.assertEqual(self.saved, [])

    def test_change_audio_devices(self):
        self.assistant.start()
        self.assistant.set_audio("Mic", None)
        self.expect(("start", "ru"), ("audio", "Mic", None))
        self.assertEqual((self.config.microphone, self.config.speaker), ("Mic", None))
        self.assertEqual(len(self.saved), 1)
        self.assistant.set_audio("Mic", None)  # Only looks for new devices.
        self.expect(("audio", "Mic", None))
        self.assertEqual(len(self.saved), 1)
        self.press(OLD, "ru")

    def test_audio_devices_can_be_chosen_before_the_start(self):
        with patch("voice_engineer.assistant.refresh") as refresh:
            self.assistant.set_audio(None, "Headset")
        refresh.assert_called_once_with()
        self.assertEqual(self.config.speaker, "Headset")
        self.assertTrue(self.events.empty())

    def test_choose_button(self):
        self.assistant.start()
        self.expect(("start", "ru"))
        chosen = []
        thread = threading.Thread(
            target=lambda: chosen.append(self.assistant.choose_button(2))
        )
        thread.start()
        time.sleep(0.05)
        self.devices.held = {NEW}
        thread.join()
        self.assertEqual(chosen, [NEW])
        self.assertEqual(self.saved, [(NEW, "ru")])
        # The press that chose the button is not a request.
        time.sleep(0.05)
        self.devices.held = set()
        self.press(NEW, "ru")

    def test_button_stays_if_nothing_is_pressed(self):
        self.assistant.start()
        self.expect(("start", "ru"))
        self.assertIsNone(self.assistant.choose_button(0.03))
        self.assertEqual(self.saved, [])
        self.press(OLD, "ru")

    def test_choosing_a_button_can_be_cancelled(self):
        self.assistant.start()
        self.expect(("start", "ru"))
        self.assertIsNone(self.assistant.choose_button(60, lambda: True))
        self.press(OLD, "ru")

    def test_language_can_be_chosen_before_the_start(self):
        self.assistant.set_language("ru")
        self.assertEqual(self.saved, [(OLD, "ru")])
        self.assertTrue(self.events.empty())

    def test_starts_without_a_button(self):
        self.config.push_to_talk = None
        self.assistant.start()
        self.expect(("start", "ru"))
        self.assertEqual(self.devices.opened, 0)

    def test_nothing_is_left_running_if_the_button_cannot_be_watched(self):
        self.devices.error = InputUnavailableError("none")
        with self.assertRaises(InputUnavailableError):
            self.assistant.start()
        self.expect(("start", "ru"), ("stop", "ru"))


if __name__ == "__main__":
    unittest.main()
