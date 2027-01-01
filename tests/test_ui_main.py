import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QApplication

from voice_engineer.config import Config
from voice_engineer.input.bindings import KeyboardBinding
from voice_engineer.ui.application import get_application
from voice_engineer.ui.main import run
from voice_engineer.ui.window import Window

TIMEOUT = 5.0


class Timer(QTimer):
    """Remembers single shots, so that they do not outlive the test."""

    single_shots: list[QTimer] = []

    @staticmethod
    def singleShot(milliseconds, callback):
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(callback)
        timer.start(milliseconds)
        Timer.single_shots.append(timer)


class UiMainTest(unittest.TestCase):
    """Starts the program with its window, but without the real assistant."""

    def setUp(self):
        self.qt = get_application()
        # Fails with the exit code -1 instead of hanging.
        watchdog = QTimer()
        watchdog.timeout.connect(lambda: self.qt.exit(-1))
        watchdog.start(int(TIMEOUT * 1000))
        self.addCleanup(watchdog.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.config = Config(KeyboardBinding("f13"), "en", check_updates=False)
        self.start(patch("voice_engineer.ui.main.QTimer", Timer))
        self.already_running = self.start(
            patch("voice_engineer.ui.main.show_already_running")
        )
        self.assistant = self.start(patch("voice_engineer.assistant.Assistant"))
        self.addCleanup(signal.signal, signal.SIGINT, signal.getsignal(signal.SIGINT))
        self.addCleanup(self.clean_up)

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def clean_up(self):
        for thread in threading.enumerate():
            if thread.name == "tasks":
                thread.join(TIMEOUT)
        for timer in Timer.single_shots:
            timer.stop()
        Timer.single_shots.clear()
        if self.assistant.called:  # Otherwise nothing is connected.
            self.qt.lastWindowClosed.disconnect()
        self.qt.processEvents()

    def run_until_started(self, action):
        """Run the program and call `action` with the window when it has started."""

        def check():
            if self.assistant.return_value.start.called:
                timer.stop()
                (window,) = (
                    w for w in QApplication.topLevelWidgets() if self.is_open(w)
                )
                action(window)

        timer = QTimer()
        timer.timeout.connect(check)
        timer.start(5)
        return run(self.config, self.save, self.folder, False)

    def is_open(self, widget):
        return isinstance(widget, Window) and widget.isVisible()

    def save(self, config):
        pass

    def test_closing_the_window_stops_the_assistant(self):
        self.assertEqual(self.run_until_started(lambda window: window.close()), 0)
        self.assertEqual(self.assistant.call_args.args[:2], (self.config, self.save))
        self.assistant.return_value.stop.assert_called_once_with()

    def test_ctrl_c_closes_the_window(self):
        code = self.run_until_started(lambda window: signal.raise_signal(signal.SIGINT))
        self.assertEqual(code, 0)
        self.assistant.return_value.stop.assert_called_once_with()

    def test_quits_even_if_the_assistant_hangs(self):
        go_on = threading.Event()
        self.addCleanup(go_on.set)
        self.assistant.return_value.stop.side_effect = lambda: go_on.wait(TIMEOUT)
        with patch("voice_engineer.ui.main.CLOSE_TIMEOUT_MS", 50):
            started = time.monotonic()
            self.assertEqual(self.run_until_started(lambda window: window.close()), 0)
        self.assertLess(time.monotonic() - started, TIMEOUT)

    def test_second_copy_does_not_start(self):
        file = self.folder / "voice-engineer.lock"
        lock = QLockFile(str(file))
        self.assertTrue(lock.tryLock(0))
        self.addCleanup(lock.unlock)
        hour_ago = time.time() - 3600  # The first copy has been running for long.
        os.utime(file, (hour_ago, hour_ago))
        self.assertEqual(run(self.config, self.save, self.folder, False), 1)
        self.already_running.assert_called_once_with("en")
        self.assistant.assert_not_called()

    def test_can_be_started_again(self):
        for _ in range(2):
            self.assistant.return_value.start.reset_mock()
            self.assertEqual(self.run_until_started(lambda window: window.close()), 0)
        self.already_running.assert_not_called()

    def test_starts_after_a_crash(self):
        lock = self.folder / "voice-engineer.lock"
        crash = (
            "import os, sys; from PySide6.QtCore import QLockFile;"
            "lock = QLockFile(sys.argv[1]); assert lock.tryLock(0); os._exit(0)"
        )
        subprocess.run([sys.executable, "-c", crash, str(lock)], check=True, timeout=30)
        self.assertEqual(self.run_until_started(lambda window: window.close()), 0)
        self.already_running.assert_not_called()


if __name__ == "__main__":
    unittest.main()
