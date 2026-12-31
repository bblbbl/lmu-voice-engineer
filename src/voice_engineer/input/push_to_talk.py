"""Push-to-talk detection, independent of the operating system."""

import logging
import threading
import time
from collections.abc import Callable

from . import open_devices as open_system_devices
from .bindings import Binding
from .devices import InputDevices

POLL_SECONDS = 0.01

_log = logging.getLogger(__name__)


class PushToTalk:
    """Watches one button on its own thread.

    `on_press` and `on_release` are called on that thread, always in pairs. They
    must return at once, so hand the work over to another thread. A button that
    is already held when watching starts is ignored until it is released.
    """

    def __init__(
        self,
        binding: Binding,
        on_press: Callable[[], None],
        on_release: Callable[[], None],
        open_devices: Callable[[], InputDevices] = open_system_devices,
    ) -> None:
        self._binding = binding
        self._on_press = on_press
        self._on_release = on_release
        self._open_devices = open_devices
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start watching. Raises InputUnavailableError if that is impossible."""
        if self._thread is not None:
            return
        self._stopping.clear()
        opened = threading.Event()
        errors: list[Exception] = []
        self._thread = threading.Thread(
            target=self._run, args=(opened, errors), name="push-to-talk", daemon=True
        )
        self._thread.start()
        opened.wait()
        if errors:
            self.stop()
            raise errors[0]

    def stop(self) -> None:
        """Stop watching. Releases the button first if it is held.

        Do not call it from `on_press` or `on_release`.
        """
        if self._thread is not None:
            self._stopping.set()
            self._thread.join()
            self._thread = None

    def _run(self, opened: threading.Event, errors: list[Exception]) -> None:
        # Devices have to be opened on the thread that reads them.
        try:
            devices = self._open_devices()
        except Exception as error:
            errors.append(error)
            return
        finally:
            opened.set()

        try:
            self._watch(devices)
        except Exception:
            _log.exception("Push-to-talk has stopped working")
        finally:
            devices.close()

    def _watch(self, devices: InputDevices) -> None:
        ready = False
        held = False
        try:
            while not self._stopping.wait(POLL_SECONDS):
                pressed = devices.is_pressed(self._binding)
                if not ready:
                    ready = not pressed
                elif pressed != held:
                    held = pressed
                    self._notify(self._on_press if held else self._on_release)
        finally:
            if held:
                self._notify(self._on_release)

    def _notify(self, callback: Callable[[], None]) -> None:
        try:
            callback()
        except Exception:
            _log.exception("Push-to-talk callback failed")


def detect_binding(
    devices: InputDevices,
    timeout: float,
    cancelled: Callable[[], bool] = lambda: False,
) -> Binding | None:
    """Wait for the user to press the button they want to bind.

    Whatever is already held, such as a latching switch on a wheel, is ignored
    until it is released. Returns None if nothing is pressed in time or
    `cancelled` returns true.
    """
    deadline = time.monotonic() + timeout
    held = devices.all_pressed()
    while time.monotonic() < deadline and not cancelled():
        time.sleep(POLL_SECONDS)
        pressed = devices.all_pressed()
        if new := pressed - held:
            return min(new, key=str)
        held = pressed
    return None
