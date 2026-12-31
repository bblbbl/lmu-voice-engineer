"""Push-to-talk input from a keyboard or a game controller."""

import sys

from .devices import InputDevices, InputUnavailableError


def open_devices() -> InputDevices:
    """Open the input devices of this computer.

    Use and close the result on the thread that called this function.
    """
    if sys.platform != "win32":
        raise InputUnavailableError("Input is supported only on Windows")
    from .windows import WindowsInputDevices

    return WindowsInputDevices()
