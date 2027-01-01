"""Starts the program with its window."""

import signal
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer

from ..config import Config
from ..log import NAME as LOG_NAME
from .application import get_application
from .controller import Controller
from .messages import show_already_running
from .update_checker import UpdateChecker
from .window import Window

CLOSE_TIMEOUT_MS = 10_000


def run(
    config: Config, save: Callable[[Config], None], folder: Path, first_run: bool
) -> int:
    """Returns the exit code. `folder` is where the settings are."""
    qt = get_application()

    # Two copies would both carry out every command.
    lock = QLockFile(str(folder / "voice-engineer.lock"))
    lock.setStaleLockTime(0)  # Only a lock of a dead process is stale.
    if not lock.tryLock(100) and lock.error() == QLockFile.LockError.LockFailedError:
        show_already_running(config.language)
        return 1

    def create_assistant(on_status, on_progress):
        from ..assistant import Assistant

        return Assistant(config, save, on_status, on_progress)

    controller = Controller(create_assistant)
    window = Window(
        controller, UpdateChecker(), config, save, folder / LOG_NAME, first_run
    )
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
