"""The interface between push-to-talk and the operating system."""

from typing import Protocol

from .bindings import Binding


class InputUnavailableError(Exception):
    """Input devices cannot be read on this computer."""


class InputDevices(Protocol):
    """Reads the current state of keys and buttons, whichever window has focus."""

    def is_pressed(self, binding: Binding) -> bool:
        """False also when the device is not connected."""
        ...

    def all_pressed(self) -> set[Binding]:
        """Every key and button held right now, on all devices."""
        ...

    def close(self) -> None: ...
