import logging
import os
import sys
import tempfile
import unittest
from logging.handlers import RotatingFileHandler
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from voice_engineer import log
from voice_engineer.__main__ import main
from voice_engineer.config import Config, load_config, save_config
from voice_engineer.ui import messages
from voice_engineer.version import VERSION


class MainTest(unittest.TestCase):
    """Starts the program without its main window."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.json"
        self.start(patch("voice_engineer.__main__.default_path", lambda: self.path))
        self.start(patch("voice_engineer.log.set_up"))
        self.run = self.start(patch("voice_engineer.ui.main.run", return_value=0))
        self.ask = self.start(patch("voice_engineer.ui.messages.ask_to_reset_settings"))
        self.show = self.start(patch("voice_engineer.ui.messages.show_failure"))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def main(self, *args):
        with (
            patch.object(sys, "argv", ["voice-engineer", *args]),
            self.assertRaises(SystemExit) as exit,
        ):
            main()
        return exit.exception.code

    def test_first_start(self):
        self.assertEqual(self.main(), 0)
        config, _, folder, first_run = self.run.call_args.args
        self.assertEqual(
            (config, folder, first_run), (Config(), self.path.parent, True)
        )

    def test_later_start(self):
        save_config(Config(language="en"), self.path)
        self.main()
        config, _, _, first_run = self.run.call_args.args
        self.assertEqual((config, first_run), (Config(language="en"), False))

    def test_language(self):
        self.main("--language", "en")
        self.assertEqual(load_config(self.path).language, "en")
        self.assertFalse(self.run.call_args.args[3])

    def test_broken_settings_are_reset(self):
        self.path.write_text("broken")
        self.ask.return_value = True
        with self.assertLogs():
            self.assertEqual(self.main(), 0)
        config, _, _, first_run = self.run.call_args.args
        self.assertEqual((config, first_run), (Config(), True))
        kept = self.path.with_name("config.broken.json")
        self.assertEqual(kept.read_text(), "broken")

    def test_broken_settings_are_left_alone(self):
        self.path.write_text("broken")
        self.ask.return_value = False
        with self.assertLogs():
            self.assertEqual(self.main(), 1)
        self.run.assert_not_called()
        self.assertEqual(self.path.read_text(), "broken")

    def test_unexpected_error_is_shown(self):
        error = OSError("no space left")
        self.run.side_effect = error
        with self.assertLogs():
            self.assertEqual(self.main(), 1)
        self.show.assert_called_once_with(error, self.path.with_name(log.NAME))


class MessagesTest(unittest.TestCase):
    def answer(self, role):
        """Press a button of the message that is about to be shown."""

        def press():
            box = QApplication.activeModalWidget()
            self.text = box.text() + box.informativeText()
            next(b for b in box.buttons() if box.buttonRole(b) == role).click()

        messages.get_application()
        QTimer.singleShot(0, press)

    def test_ask_to_reset_settings(self):
        for role, reset in (
            (QMessageBox.ButtonRole.AcceptRole, True),
            (QMessageBox.ButtonRole.RejectRole, False),
        ):
            self.answer(role)
            answer = messages.ask_to_reset_settings(ValueError("line 1"))
            self.assertEqual(answer, reset)
            self.assertIn("line 1", self.text)

    def test_show_failure(self):
        self.answer(QMessageBox.ButtonRole.RejectRole)
        messages.show_failure(OSError("no space left"), Path("the.log"))
        self.assertIn("OSError: no space left", self.text)
        self.assertIn("the.log", self.text)


class LogTest(unittest.TestCase):
    def test_works_without_a_console(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(sys, "stderr", None),
            patch.object(sys, "excepthook"),
            patch("threading.excepthook"),
            patch("logging.basicConfig") as configure,
        ):
            with self.assertLogs("voice_engineer.log") as logs:
                log.set_up(Path(folder))
            self.assertIn(VERSION, logs.output[0])
            (handler,) = configure.call_args.kwargs["handlers"]
            handler.close()
            self.assertIsInstance(handler, RotatingFileHandler)
            with self.assertLogs("voice_engineer.log", logging.CRITICAL) as logs:
                error = RuntimeError("lost otherwise")
                sys.excepthook(RuntimeError, error, None)
            self.assertIn("lost otherwise", logs.output[0])


if __name__ == "__main__":
    unittest.main()
