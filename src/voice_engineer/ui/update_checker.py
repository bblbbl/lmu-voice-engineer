"""Looks for a new version without blocking the window."""

import logging
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal

from ..updates import newest_version

_log = logging.getLogger(__name__)


class UpdateChecker(QObject):
    """`checked` arrives on the thread of the window, and only after a success."""

    checked = Signal(object)  # The newest version, None if there are no releases.

    def __init__(self, find: Callable[[], str | None] = newest_version) -> None:
        super().__init__()
        self._find = find
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Does nothing if it is already looking."""
        if self._thread is None or not self._thread.is_alive():
            # A daemon, so that a slow connection cannot keep the program alive.
            self._thread = threading.Thread(
                target=self._check, name="updates", daemon=True
            )
            self._thread.start()

    def _check(self) -> None:
        try:
            version = self._find()
        except Exception as error:
            # Usually there is no internet, which is not worth telling the user.
            _log.warning("Cannot look for a new version: %s", error)
            return
        _log.info("The newest version is %s", version)
        self.checked.emit(version)
