import contextlib
import io
import logging
import os
import sys
import tempfile
import unittest
from logging.handlers import RotatingFileHandler
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from voice_engineer import log
from voice_engineer.__main__ import main
from voice_engineer.config import Config, load_config, save_config
from voice_engineer.input import InputUnavailableError
from voice_engineer.input.bindings import KeyboardBinding
from voice_engineer.locales import load_locale
from voice_engineer.speech.audio import ModelError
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


class ConsoleTest(unittest.TestCase):
    """Starts the program with the options that do not open the window."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.json"
        self.start(patch("voice_engineer.__main__.default_path", lambda: self.path))
        self.start(patch("voice_engineer.log.set_up"))
        self.window = self.start(patch("voice_engineer.__main__.open_window"))
        self.run = self.start(patch("voice_engineer.assistant.run"))
        self.ensure = self.start(patch("voice_engineer.speech.models.ensure_models"))
        self.self_test = self.start(patch("voice_engineer.self_test.run"))
        self.devices = MagicMock()
        self.open_devices = self.start(
            patch("voice_engineer.__main__.open_devices", return_value=self.devices)
        )
        self.detect = self.start(patch("voice_engineer.__main__.detect_binding"))
        self.addCleanup(lambda: self.window.assert_not_called())

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def main(self, *args):
        """Returns the exit code or the message, None if everything went well."""
        self.output = io.StringIO()
        with (
            patch.object(sys, "argv", ["voice-engineer", *args]),
            contextlib.redirect_stdout(self.output),
        ):
            try:
                main()
            except SystemExit as exit:
                return exit.code
        return None

    def test_console(self):
        config = Config(KeyboardBinding("f13"), "en")
        save_config(config, self.path)
        self.assertIsNone(self.main("--console"))
        self.assertEqual(self.ensure.call_args.args[0], load_locale("en"))
        used, save = self.run.call_args.args
        self.assertEqual(used, config)
        save(Config(language="ru"))
        self.assertEqual(load_config(self.path).language, "ru")

    def test_console_needs_a_button(self):
        self.assertIn("--bind", self.main("--console"))
        self.ensure.assert_not_called()
        self.run.assert_not_called()

    def test_console_reports_errors(self):
        save_config(Config(KeyboardBinding("f13")), self.path)
        for error in (ModelError("no model"), InputUnavailableError("no buttons")):
            with self.subTest(error=error):
                self.run.side_effect = error
                self.assertEqual(self.main("--console"), str(error))

    def test_console_leaves_broken_settings_alone(self):
        self.path.write_text("broken")
        self.assertIn("Fix or delete the file", self.main("--console"))
        self.assertEqual(self.path.read_text(), "broken")
        self.run.assert_not_called()

    def test_download_models(self):
        self.assertIsNone(self.main("--download-models", "--language", "en"))
        self.assertEqual(self.ensure.call_args.args[0], load_locale("en"))
        self.assertEqual(load_config(self.path).language, "en")
        self.run.assert_not_called()

    def test_download_is_cancelled(self):
        self.ensure.side_effect = KeyboardInterrupt
        self.assertIn("cancelled", self.main("--download-models"))

    def test_bind(self):
        save_config(Config(language="en"), self.path)
        self.detect.return_value = KeyboardBinding("f13")
        self.assertIsNone(self.main("--bind"))
        self.assertEqual(
            load_config(self.path), Config(KeyboardBinding("f13"), language="en")
        )
        self.devices.close.assert_called_once_with()

    def test_bind_without_a_press_changes_nothing(self):
        save_config(Config(KeyboardBinding("f13")), self.path)
        self.detect.return_value = None
        self.assertIn("unchanged", self.main("--bind"))
        self.assertEqual(load_config(self.path).push_to_talk, KeyboardBinding("f13"))
        self.devices.close.assert_called_once_with()

    def test_bind_where_buttons_cannot_be_read(self):
        self.open_devices.side_effect = InputUnavailableError("only on Windows")
        self.assertEqual(self.main("--bind"), "only on Windows")

    def test_self_test(self):
        self.assertIsNone(self.main("--self-test", "--language", "en"))
        self.self_test.assert_called_once_with("en")

    def test_self_test_fails(self):
        self.self_test.side_effect = RuntimeError("no voice")
        with self.assertLogs() as logs:
            self.assertEqual(self.main("--self-test"), 1)
        self.assertIn("no voice", logs.output[0])

    def test_diagnose(self):
        # Works even with broken settings, and leaves them alone.
        self.path.write_text("broken")
        with (
            patch("voice_engineer.game.client.Client"),
            patch("voice_engineer.game.telemetry.TelemetryReader"),
            patch("voice_engineer.diagnostics.collect", return_value={"menu": 1}),
        ):
            self.assertIsNone(self.main("--diagnose"))
        (report,) = set(self.path.parent.iterdir()) - {self.path}
        self.assertIn(str(report), self.output.getvalue())
        self.assertIn("driver names", self.output.getvalue())
        self.assertEqual(self.path.read_text(), "broken")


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
