import queue
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from voice_engineer.config import Config, ConfigError, load_config, save_config
from voice_engineer.input import InputUnavailableError, open_devices
from voice_engineer.input.bindings import ControllerBinding, KeyboardBinding
from voice_engineer.input.push_to_talk import PushToTalk, detect_binding

KEY = KeyboardBinding("f13")
BUTTON = ControllerBinding("0006346e-0000-0000-0000-504944564944", 40, "Руль")


class FakeDevices:
    def __init__(self, *held):
        self.held = set(held)
        self.polled = threading.Semaphore(0)
        self.closed = False
        self.error = None

    def is_pressed(self, binding):
        if self.error:
            raise self.error
        pressed = binding in self.held
        self.polled.release()
        return pressed

    def all_pressed(self):
        return set(self.held)

    def close(self):
        self.closed = True


class PushToTalkTest(unittest.TestCase):
    def watch(self, devices, binding=KEY, on_press=None):
        self.events = queue.Queue()
        ptt = PushToTalk(
            binding,
            on_press or (lambda: self.events.put("press")),
            lambda: self.events.put("release"),
            lambda: devices,
        )
        ptt.start()
        self.addCleanup(ptt.stop)
        self.wait_for_polls(devices)
        return ptt

    def wait_for_polls(self, devices):
        while devices.polled.acquire(blocking=False):
            pass
        for _ in range(2):
            self.assertTrue(devices.polled.acquire(timeout=2))

    def next_event(self):
        return self.events.get(timeout=2)

    def test_press_and_release(self):
        for binding in (KEY, BUTTON):
            with self.subTest(binding=binding):
                devices = FakeDevices()
                self.watch(devices, binding)
                for _ in range(2):
                    devices.held = {binding}
                    self.assertEqual(self.next_event(), "press")
                    self.wait_for_polls(devices)
                    devices.held = set()
                    self.assertEqual(self.next_event(), "release")
                self.assertTrue(self.events.empty())

    def test_ignores_button_held_from_the_start(self):
        devices = FakeDevices(KEY)
        self.watch(devices)
        devices.held = set()
        self.wait_for_polls(devices)
        self.assertTrue(self.events.empty())
        devices.held = {KEY}
        self.assertEqual(self.next_event(), "press")

    def test_stop_releases_held_button(self):
        devices = FakeDevices()
        ptt = self.watch(devices)
        devices.held = {KEY}
        self.assertEqual(self.next_event(), "press")
        ptt.stop()
        self.assertEqual(self.next_event(), "release")
        self.assertTrue(devices.closed)

    def test_survives_failing_callback(self):
        devices = FakeDevices()
        with self.assertLogs("voice_engineer.input.push_to_talk"):
            self.watch(devices, on_press=lambda: 1 / 0)
            devices.held = {KEY}
            self.wait_for_polls(devices)
            devices.held = set()
            self.assertEqual(self.next_event(), "release")

    def test_device_failure_releases_held_button(self):
        devices = FakeDevices()
        self.watch(devices)
        devices.held = {KEY}
        self.assertEqual(self.next_event(), "press")
        with self.assertLogs("voice_engineer.input.push_to_talk"):
            devices.error = OSError("broken")
            self.assertEqual(self.next_event(), "release")

    def test_devices_cannot_be_opened(self):
        def fail():
            raise InputUnavailableError("none")

        ptt = PushToTalk(KEY, lambda: None, lambda: None, fail)
        with self.assertRaises(InputUnavailableError):
            ptt.start()


class DetectBindingTest(unittest.TestCase):
    def detect(self, *states, timeout=2):
        devices = FakeDevices()
        remaining = list(states)
        devices.all_pressed = lambda: (
            remaining.pop(0) if len(remaining) > 1 else remaining[0]
        )
        return detect_binding(devices, timeout)

    def test_new_press(self):
        self.assertEqual(self.detect(set(), {BUTTON}), BUTTON)

    def test_ignores_what_is_already_held(self):
        self.assertEqual(self.detect({KEY}, {KEY}, {KEY, BUTTON}), BUTTON)

    def test_held_button_counts_after_release(self):
        self.assertEqual(self.detect({KEY}, set(), {KEY}), KEY)

    def test_timeout(self):
        self.assertIsNone(self.detect({KEY}, timeout=0.05))


class ConfigTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "new" / "config.json"

    def test_round_trip(self):
        for binding in (KEY, BUTTON, None):
            with self.subTest(binding=binding):
                save_config(Config(binding, "en"), self.path)
                loaded = load_config(self.path)
                self.assertEqual(loaded, Config(binding, "en"))
                self.assertEqual(str(loaded.push_to_talk), str(binding))

    def test_overlay(self):
        config = Config(
            microphone="Микрофон (USB)",
            speaker="Headset",
            overlay=True,
            overlay_position=(-1920, 40),
            overlay_size=96,
            check_updates=False,
            updates_checked=1_800_000_000,
            newest_version="0.2.0",
        )
        save_config(config, self.path)
        self.assertEqual(load_config(self.path), config)

    def test_file_of_an_older_version(self):
        self.path.parent.mkdir()
        self.path.write_text('{"push_to_talk": null, "language": "en"}')
        self.assertEqual(load_config(self.path), Config(language="en"))

    def test_missing_file(self):
        self.assertEqual(load_config(self.path), Config())

    def test_invalid_file(self):
        self.path.parent.mkdir()
        for text in (
            "",
            "[]",
            '{"push_to_talk": 1}',
            '{"language": "de"}',
            '{"push_to_talk": {}}',
            '{"microphone": 1}',
            '{"speaker": []}',
            '{"check_updates": 1}',
            '{"updates_checked": true}',
            '{"newest_version": 2}',
            '{"overlay": 1}',
            '{"overlay_size": 5}',
            '{"overlay_size": []}',
            '{"overlay_position": 1}',
            '{"overlay_position": [1]}',
            '{"overlay_position": [1, "2"]}',
            '{"push_to_talk": {"type": "mouse"}}',
            '{"push_to_talk": {"type": "keyboard", "key": "nope"}}',
            '{"push_to_talk": {"type": "keyboard", "key": []}}',
            '{"push_to_talk": {"type": "controller", "product": "x", "button": 0}}',
            '{"push_to_talk": {"type": "controller", "product": 1, "button": 1}}',
        ):
            with self.subTest(text=text):
                self.path.write_text(text)
                with self.assertRaises(ConfigError):
                    load_config(self.path)


class SystemDevicesTest(unittest.TestCase):
    @unittest.skipIf(sys.platform == "win32", "not for Windows")
    def test_other_systems_are_not_supported(self):
        with self.assertRaises(InputUnavailableError):
            open_devices()

    @unittest.skipUnless(sys.platform == "win32", "needs Windows")
    def test_windows(self):
        devices = open_devices()
        try:
            self.assertIsInstance(devices.all_pressed(), set)
            self.assertIsInstance(devices.is_pressed(KEY), bool)
            missing = ControllerBinding("00000000-0000-0000-0000-000000000000", 1)
            self.assertFalse(devices.is_pressed(missing))
        finally:
            devices.close()


if __name__ == "__main__":
    unittest.main()
