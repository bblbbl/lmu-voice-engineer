import os
import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from voice_engineer.config import Config
from voice_engineer.input import InputUnavailableError
from voice_engineer.input.bindings import ControllerBinding, KeyboardBinding
from voice_engineer.locales import LANGUAGES, load_locale
from voice_engineer.speech.audio import AudioDeviceError, ModelError
from voice_engineer.speech.devices import AudioDevice, AudioDevices
from voice_engineer.status import Problem, State, Status
from voice_engineer.ui.controller import Controller
from voice_engineer.ui.icons import APP_ICON_SIZES, app_icon, paint_state
from voice_engineer.ui.update_checker import UpdateChecker
from voice_engineer.ui.window import Window
from voice_engineer.version import VERSION

KEY = KeyboardBinding("f13")
BUTTON = ControllerBinding("0006346e-0000-0000-0000-504944564944", 40, "Wheel")


class FakeAssistant:
    def __init__(self, config):
        self.config = config
        self.calls = queue.Queue()
        self.error = None
        self.download = False
        self.may_go_on = threading.Event()
        self.may_go_on.set()
        self.pressed = None
        self.running = False
        self.devices = AudioDevices(
            (AudioDevice("Mic", "Mic"), AudioDevice("Cut na", "Cut name")),
            (AudioDevice("Headset", "Headset"),),
        )

    def create(self, on_status, on_progress):
        self.on_status = on_status
        self.on_progress = on_progress
        return self

    def start(self):
        if self.running:
            return
        self.calls.put("start")
        self._load()
        self.running = True

    def stop(self):
        self.calls.put("stop")

    def set_language(self, language):
        self.calls.put(language)
        if self.running:
            self._load()
        self.config.language = language

    def audio_devices(self):
        return self.devices

    def set_audio(self, microphone, speaker):
        self.calls.put((microphone, speaker))
        if self.error:
            raise self.error
        self.config.microphone = microphone
        self.config.speaker = speaker

    def choose_button(self, timeout, cancelled):
        while not cancelled():
            if self.pressed:
                self.config.push_to_talk = self.pressed
                return self.pressed
            if self.may_go_on.wait(0.005):
                return None  # Out of time.
        return None

    def _load(self):
        while self.download:
            self.on_progress(50_000_000, 100_000_000)
            time.sleep(0.005)
        self.may_go_on.wait(2)
        if self.error:
            raise self.error


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        self.newest = None
        self.version_requests = 0
        # Most tests do not look for updates.
        self.updates = {"check_updates": False}

    def open(
        self, binding=KEY, first_run=False, overlay=False, position=None, **changes
    ):
        self.config = Config(
            binding,
            "en",
            overlay=overlay,
            overlay_position=position,
            **self.updates,
        )
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "voice-engineer.log"
        self.saved = []
        self.save_error = None
        self.assistant = FakeAssistant(self.config)
        for name, value in changes.items():
            setattr(self.assistant, name, value)
        self.controller = Controller(self.assistant.create)
        self.closed = []
        self.controller.closed.connect(lambda: self.closed.append(True))
        self.window = Window(
            self.controller,
            UpdateChecker(self.find_version),
            self.config,
            self.save,
            self.log,
            first_run,
        )
        self.window.show()
        self.addCleanup(self.close)

    def find_version(self):
        self.version_requests += 1
        if isinstance(self.newest, Exception):
            raise self.newest
        return self.newest

    def save(self, config):
        if self.save_error:
            raise self.save_error
        self.saved.append((config.overlay, config.overlay_position))

    def close(self):
        self.assistant.may_go_on.set()
        self.window.close()
        self.wait(lambda: self.closed)

    def wait(self, condition):
        deadline = time.monotonic() + 3
        while not condition():
            self.assertLess(time.monotonic(), deadline, "Timed out")
            self.qt.processEvents()
            time.sleep(0.002)

    def wait_for_title(self, title):
        self.wait(lambda: self.window.title.text() == title)

    def show_status(self, *args, **kwargs):
        self.assistant.on_status(Status(*args, **kwargs))

    def test_states(self):
        self.open()
        for state, title in {
            State.WAITING: "Waiting for a command",
            State.LISTENING: "Listening",
            State.PROCESSING: "Working on it",
            State.SUCCESS: "Done",
            State.FAILURE: "That didn't work",
            State.NOT_READY: "Not ready",
        }.items():
            with self.subTest(state):
                self.wait(lambda: hasattr(self.assistant, "on_status"))
                self.show_status(state)
                self.wait_for_title(title)

    def test_shows_what_was_heard_and_replied(self):
        self.open()
        self.wait_for_title("Not ready")
        self.show_status(State.FAILURE, heard="energy [unk]", reply="Say again?")
        self.wait(lambda: self.window.reply.text() == "Say again?")
        self.assertEqual(self.window.heard.text(), "Heard: “energy …”")

    def test_problems(self):
        self.open(binding=None)
        self.wait_for_title("Not ready")
        self.assertIn("Choose", self.window.detail.text())
        self.show_status(State.NOT_READY, frozenset(Problem))
        self.wait(lambda: "microphone" in self.window.detail.text())
        self.assertIn("game", self.window.detail.text())

    def test_first_run_asks_for_the_language(self):
        self.open(binding=None, first_run=True)
        self.assertTrue(self.window.welcome_buttons["ru"].isVisible())
        self.assertTrue(self.assistant.calls.empty())
        self.window.welcome_buttons["ru"].click()
        self.wait_for_title("Не готов")
        self.assertEqual(self.assistant.calls.get(timeout=2), "ru")
        self.assertEqual(self.assistant.calls.get(timeout=2), "start")
        self.assertFalse(self.window.welcome_buttons["ru"].isVisible())

    def test_change_language(self):
        self.open()
        self.wait_for_title("Not ready")
        self.window.languages["ru"].click()
        self.wait_for_title("Не готов")
        self.assertTrue(self.window.languages["ru"].isChecked())

    def test_failed_change_of_language(self):
        self.open()
        self.wait_for_title("Not ready")
        self.assistant.error = ModelError("no internet")
        with self.assertLogs("voice_engineer.ui.controller"):
            self.window.languages["ru"].click()
            self.wait(self.window.error_text.isVisible)
        self.assertEqual(self.window.error_detail.text(), "no internet")
        self.assertTrue(self.window.languages["en"].isChecked())
        self.assertFalse(self.window.retry.isVisible())  # Still running.

    def test_retry_after_a_failed_start(self):
        with self.assertLogs("voice_engineer.ui.controller"):
            self.open(error=ModelError("no internet"))
            self.wait_for_title("Not running")
        self.assistant.error = None
        self.window.retry.click()
        self.wait_for_title("Not ready")
        self.assertFalse(self.window.activity.isVisible())

    def test_download(self):
        self.open(download=True)
        self.wait(lambda: self.window.bar.maximum() == 100_000_000)
        self.assertEqual(self.window.bar.value(), 50_000_000)
        self.assertIn("50 of 100 MB", self.window.activity_text.text())
        self.assertFalse(self.window.button_change.isEnabled())
        self.window.close()  # Cancels it.
        self.wait(lambda: self.closed)

    def test_choose_button(self):
        self.open(binding=None)
        self.wait_for_title("Not ready")
        self.assistant.may_go_on.clear()
        self.window.button_change.click()
        self.wait(lambda: "Press" in self.window.button_text.text())
        self.assistant.pressed = BUTTON
        self.wait(lambda: self.window.button_text.text() == "Button 40, Wheel")

    def test_cancel_choosing_a_button(self):
        self.open()
        self.wait_for_title("Not ready")
        self.assistant.may_go_on.clear()
        self.window.button_change.click()
        self.wait(lambda: self.window.button_change.text() == "Cancel")
        self.window.button_change.click()
        self.wait(lambda: self.window.button_change.text() == "Change")
        self.assertEqual(self.window.button_text.text(), "Key F13")

    def test_no_button_pressed_in_time(self):
        self.open()
        self.wait_for_title("Not ready")
        self.window.button_change.click()
        self.wait(lambda: "Nothing was pressed" in self.window.button_text.text())

    def test_buttons_cannot_be_read(self):
        with self.assertLogs("voice_engineer.ui.controller"):
            self.open(error=InputUnavailableError("none"))
            self.wait_for_title("Not running")
        self.assertIn("Buttons", self.window.error_text.text())

    def choose(self, devices, text):
        """As a click would."""
        index = devices.findText(text)
        devices.setCurrentIndex(index)
        devices.activated.emit(index)

    def texts(self, devices):
        return [devices.itemText(index) for index in range(devices.count())]

    def test_choose_audio_devices(self):
        self.open()
        self.wait(self.window.microphones.isEnabled)
        self.assertEqual(
            self.texts(self.window.microphones), ["System default", "Mic", "Cut name"]
        )
        self.assertEqual(self.window.microphones.currentText(), "System default")
        self.choose(self.window.microphones, "Cut name")
        self.wait(lambda: self.config.microphone == "Cut na")
        self.wait(self.window.speakers.isEnabled)
        self.assertEqual(self.window.microphones.currentText(), "Cut name")
        self.choose(self.window.speakers, "Headset")
        self.wait(lambda: self.config.speaker == "Headset")
        self.assertEqual(self.config.microphone, "Cut na")
        self.wait(self.window.microphones.isEnabled)
        self.choose(self.window.microphones, "System default")
        self.wait(lambda: self.config.microphone is None)

    def test_update_audio_devices(self):
        self.open()
        self.config.speaker = "Headset"
        self.wait(self.window.speakers.isEnabled)
        self.assertEqual(self.window.speakers.currentText(), "Headset")
        self.assistant.devices = AudioDevices()
        self.window.audio_update.click()
        self.wait(lambda: self.window.microphones.count() == 1)
        # The choice is kept until it is connected again.
        self.assertEqual(self.window.speakers.currentText(), "Not connected: Headset")
        self.assertEqual(self.assistant.calls.get(timeout=2), "start")
        self.assertEqual(self.assistant.calls.get(timeout=2), (None, "Headset"))

    def test_failed_change_of_audio_devices(self):
        self.open()
        self.wait(self.window.microphones.isEnabled)
        self.assistant.error = AudioDeviceError("broken")
        with self.assertLogs("voice_engineer.ui.controller"):
            self.choose(self.window.microphones, "Mic")
            self.wait(self.window.error_text.isVisible)
        self.assertIn("audio devices", self.window.error_text.text())
        self.assertEqual(self.window.microphones.currentText(), "System default")

    def test_scrolling_does_not_change_the_device(self):
        self.open()
        self.wait(self.window.microphones.isEnabled)
        center = QPointF(self.window.microphones.rect().center())
        event = QWheelEvent(
            center,
            self.window.microphones.mapToGlobal(center),
            QPoint(),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(self.window.microphones, event)
        self.assertEqual(self.window.microphones.currentIndex(), 0)

    def test_switch_overlay(self):
        self.open()
        self.assertFalse(self.window.overlay.isVisible())
        self.assertFalse(self.window.overlay_move.isVisible())
        self.window.overlay_switch.click()
        self.assertTrue(self.window.overlay.isVisible())
        self.assertEqual(self.window.overlay_switch.text(), "Turn off")
        self.window.overlay_switch.click()
        self.assertFalse(self.window.overlay.isVisible())
        self.assertEqual(self.saved, [(True, None), (False, None)])

    def test_overlay_is_restored_and_closed_with_the_window(self):
        self.open(overlay=True, position=(30, 50))
        self.assertTrue(self.window.overlay.isVisible())
        self.assertEqual(self.window.overlay.pos(), QPoint(30, 50))
        self.close()
        self.assertFalse(self.window.overlay.isVisible())

    def test_overlay_does_not_disturb_the_game(self):
        self.open(overlay=True)
        overlay = self.window.overlay
        flags = (
            Qt.WindowType.WindowTransparentForInput,
            Qt.WindowType.WindowDoesNotAcceptFocus,
            Qt.WindowType.WindowStaysOnTopHint,
        )
        self.window.overlay_move.click()
        self.assertFalse(overlay.windowFlags() & flags[0])
        self.window.overlay_move.click()
        for flag in flags:
            self.assertTrue(overlay.windowFlags() & flag)
        self.assertTrue(overlay.isVisible())

    def test_move_overlay(self):
        self.open(overlay=True, position=(30, 50))
        overlay = self.window.overlay
        self.window.overlay_move.click()
        self.assertEqual(self.window.overlay_move.text(), "Done")
        left = Qt.MouseButton.LeftButton
        QTest.mousePress(overlay, left, pos=QPoint(10, 10))
        QTest.mouseMove(overlay, QPoint(35, 30))
        QTest.mouseRelease(overlay, left, pos=QPoint(10, 10))
        self.assertEqual(overlay.pos(), QPoint(55, 70))
        self.assertEqual(self.saved, [(True, (55, 70))])
        self.window.overlay_move.click()
        self.assertEqual(overlay.pos(), QPoint(55, 70))

    def test_resize_overlay(self):
        self.open(overlay=True, position=(100, 200))
        overlay = self.window.overlay
        self.assertTrue(self.window.sizes[64].isChecked())
        self.window.sizes[96].click()
        self.assertEqual(overlay.width(), 96)
        self.assertEqual(overlay.pos(), QPoint(84, 184))  # The same middle.
        self.assertEqual(self.config.overlay_size, 96)
        self.assertEqual(self.saved[-1], (True, (84, 184)))

    def test_resized_overlay_stays_on_the_screen(self):
        self.open(overlay=True, position=(0, 0))
        self.window.sizes[128].click()
        self.assertEqual(self.window.overlay.pos(), QPoint(0, 0))
        self.assertEqual(self.window.overlay.width(), 128)

    def test_overlay_returns_from_a_disconnected_monitor(self):
        self.open(overlay=True, position=(90_000, 90_000))
        overlay = self.window.overlay
        self.assertTrue(overlay.screen().geometry().contains(overlay.geometry()))

    def test_overlay_shows_the_same_state_as_the_window(self):
        self.open(overlay=True)
        self.wait_for_title("Not ready")
        before = self.window.overlay.grab().toImage()
        self.show_status(State.LISTENING)
        self.wait_for_title("Listening")
        self.assertNotEqual(self.window.overlay.grab().toImage(), before)

    def test_new_version(self):
        self.updates = {}
        self.newest = "99.0.0"
        self.open()
        self.wait(self.window.update_card.isVisible)
        self.assertEqual(self.config.newest_version, "99.0.0")
        self.assertLess(abs(self.config.updates_checked - time.time()), 60)
        with patch("voice_engineer.ui.window.QDesktopServices.openUrl") as open_url:
            self.window.update_open.click()
        self.assertEqual(
            open_url.call_args.args[0].toString(),
            "https://github.com/bblbbl/lmu-voice-engineer/releases/tag/v99.0.0",
        )
        self.window.updates_switch.click()
        self.assertFalse(self.window.update_card.isVisible())
        self.assertFalse(self.config.check_updates)

    def test_this_is_the_newest_version(self):
        self.updates = {}
        self.newest = VERSION
        self.open()
        self.wait(lambda: self.config.updates_checked)
        self.assertFalse(self.window.update_card.isVisible())

    def test_new_version_is_remembered_and_not_asked_for_again(self):
        self.updates = {
            "updates_checked": int(time.time()) - 60,
            "newest_version": "99.0.0",
        }
        self.open()
        self.assertTrue(self.window.update_card.isVisible())
        self.wait_for_title("Not ready")
        self.assertEqual(self.version_requests, 0)

    def test_updates_are_not_looked_for_if_turned_off(self):
        self.open()
        self.wait_for_title("Not ready")
        self.assertEqual(self.version_requests, 0)
        self.newest = "99.0.0"
        self.window.updates_switch.click()
        self.wait(self.window.update_card.isVisible)

    def test_updates_are_not_looked_for_in_the_first_run(self):
        self.updates = {}
        self.open(binding=None, first_run=True)
        self.window.welcome_buttons["en"].click()
        self.wait_for_title("Not ready")
        self.assertEqual(self.version_requests, 0)

    def test_no_internet(self):
        self.updates = {}
        self.newest = OSError("no internet")
        with self.assertLogs("voice_engineer.ui.update_checker"):
            self.open()
            self.wait(lambda: not self.window._updates._thread.is_alive())
        self.wait_for_title("Not ready")
        self.assertFalse(self.window.activity.isVisible())
        self.assertIsNone(self.config.updates_checked)  # Tries at the next start.

    def test_version(self):
        self.open()
        self.assertEqual(self.window.version.text(), VERSION)
        self.assertRegex(VERSION, r"^\d+\.\d+")

    def test_log(self):
        self.open()
        log = self.window.log_window
        self.log.write_bytes("первая\nвтор".encode())
        self.window.log_button.click()
        self.assertTrue(log.isVisible())
        self.assertEqual(log.text.toPlainText(), "первая")
        with self.log.open("ab") as file:
            file.write("ая\nтретья\n".encode())
        log.refresh()
        self.assertEqual(log.text.toPlainText(), "первая\nвторая\nтретья")
        self.log.write_bytes(b"new\n")  # Rotated.
        log.refresh()
        self.assertTrue(log.text.toPlainText().endswith("третья\nnew"))
        log.copy.click()
        self.assertEqual(QApplication.clipboard().text(), log.text.toPlainText())
        self.close()
        self.assertFalse(log.isVisible())

    def test_log_without_a_file(self):
        self.open()
        self.window.log_button.click()
        self.assertEqual(self.window.log_window.text.toPlainText(), "")

    def test_settings_cannot_be_saved(self):
        self.open()
        self.wait_for_title("Not ready")
        self.save_error = PermissionError("read-only")
        with self.assertLogs("voice_engineer.ui.window"):
            self.window.overlay_switch.click()
        self.assertIn("could not be saved", self.window.error_text.text())

    def test_close_stops_the_assistant(self):
        self.open()
        self.wait_for_title("Not ready")
        self.close()
        self.assertEqual(self.assistant.calls.get(timeout=2), "start")
        self.assertEqual(self.assistant.calls.get(timeout=2), "stop")


class TextsTest(unittest.TestCase):
    def test_every_state_and_problem_has_a_text(self):
        for language in LANGUAGES:
            ui = load_locale(language).ui
            for state in State:
                self.assertIn(state.name.lower(), ui)
            for problem in Problem:
                self.assertIn(f"problem_{problem.name.lower()}", ui)


class IconTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def test_app_icon(self):
        sizes = {(size.width(), size.height()) for size in app_icon().availableSizes()}
        self.assertEqual(sizes, {(size, size) for size in APP_ICON_SIZES})

    def test_states_differ_in_shape(self):
        shapes = set()
        for state in State:
            image = QImage(48, 48, QImage.Format.Format_ARGB32)
            image.fill(0)
            painter = QPainter(image)
            paint_state(painter, QRectF(image.rect()), state)
            painter.end()
            alpha = image.convertToFormat(QImage.Format.Format_Alpha8)
            shapes.add(bytes(alpha.constBits()))
        self.assertEqual(len(shapes), len(State))


if __name__ == "__main__":
    unittest.main()
