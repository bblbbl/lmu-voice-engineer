"""The log file. Without a console it is the only place to look for errors."""

import logging
import platform
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .version import VERSION

NAME = "voice-engineer.log"

_log = logging.getLogger(__name__)


def set_up(folder: Path) -> None:
    """Log to a file that is kept small, and to the console if there is one."""
    folder.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(
            folder / NAME, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
    ]
    if sys.stderr is not None:  # A packaged program with a window has none.
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )
    # Otherwise unexpected errors are printed, and lost without a console.
    sys.excepthook = _log_exception
    threading.excepthook = lambda args: _log_exception(
        args.exc_type, args.exc_value, args.exc_traceback
    )
    _log.info(
        "Version %s, Python %s, %s",
        VERSION,
        platform.python_version(),
        platform.platform(),
    )


def _log_exception(kind, error, traceback) -> None:
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, error, traceback)
    else:
        _log.critical("Unexpected error", exc_info=(kind, error, traceback))
