"""Starts the program with its window."""

import signal
import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from ..config import Config
from ..locales import load_locale
from .controller import Controller
from .window import Window

CLOSE_TIMEOUT_MS = 10_000


def run(
    config: Config, save: Callable[[Config], None], folder: Path, first_run: bool
) -> int:
    """Returns the exit code. `folder` is where the settings are."""
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName("Voice Engineer")
    qt.setStyle("Fusion")  # Looks the same on every system.

    # Two copies would both carry out every command.
    lock = QLockFile(str(folder / "voice-engineer.lock"))
    lock.setStaleLockTime(0)  # Only a lock of a dead process is stale.
    if not lock.tryLock(100) and lock.error() == QLockFile.LockError.LockFailedError:
        text = load_locale(config.language).ui["already_running"]
        QMessageBox.information(None, "Voice Engineer", text)
        return 1

    def create_assistant(on_status, on_progress):
        from ..assistant import Assistant

        return Assistant(config, save, on_status, on_progress)

    controller = Controller(create_assistant)
    window = Window(controller, config, save, first_run)
    qt.setQuitOnLastWindowClosed(False)
    controller.closed.connect(qt.quit)
    # In case something hangs, such as an audio driver.
    qt.lastWindowClosed.connect(lambda: QTimer.singleShot(CLOSE_TIMEOUT_MS, qt.quit))

    # Python handles Ctrl+C only when it gets to run.
    signal.signal(signal.SIGINT, lambda *args: window.close())
    timer = QTimer()
    timer.timeout.connect(lambda: None)
    timer.start(500)

    window.show()
    code = qt.exec()
    lock.unlock()
    return code
