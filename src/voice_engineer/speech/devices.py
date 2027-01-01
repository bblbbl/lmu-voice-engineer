"""The microphones and the speakers of the computer.

PortAudio lists them once, when it is initialized. What is connected later, and
a new default device, are seen only after `refresh`.
"""

import logging
import threading
from dataclasses import dataclass
from typing import Literal

import sounddevice as sd

from .audio import AudioDeviceError

Kind = Literal["input", "output"]

MME_NAME_LENGTH = 31  # Windows cuts longer names.
# The names of the "Sound Mapper", which is not a device, end with these. The
# rest of its name depends on the language of Windows.
MAPPER_SUFFIXES = (" - Input", " - Output")

_log = logging.getLogger(__name__)
# A list must not be read while PortAudio is being initialized.
_lock = threading.Lock()


@dataclass(frozen=True)
class AudioDevice:
    name: str  # Identifies it in the settings.
    title: str  # For the user: the full name if it is known.


@dataclass(frozen=True)
class AudioDevices:
    microphones: tuple[AudioDevice, ...] = ()
    speakers: tuple[AudioDevice, ...] = ()


def audio_devices() -> AudioDevices:
    """What PortAudio knows now, nothing if it does not work."""
    try:
        with _lock:
            return AudioDevices(_devices("input"), _devices("output"))
    except sd.PortAudioError:
        _log.exception("The audio devices cannot be listed")
        return AudioDevices()


def device_index(name: str | None, kind: Kind) -> int | None:
    """Returns None for None: the default device.

    Raises AudioDeviceError if the device is not connected.
    """
    if name is None:
        return None
    try:
        with _lock:
            for device in _listed(kind):
                if device["name"] == name:
                    return device["index"]
    except sd.PortAudioError as error:
        raise AudioDeviceError(f"Cannot list audio devices: {error}") from error
    raise AudioDeviceError(f"The audio device is not connected: {name}")


def refresh() -> None:
    """Look for devices again. No stream may be open: it would stop working.

    Raises AudioDeviceError.
    """
    with _lock:
        try:
            # It may be initialized more than once, or not at all if this has failed.
            while sd._initialized:
                sd._terminate()
            sd._initialize()
        except sd.PortAudioError as error:
            raise AudioDeviceError(f"Cannot look for devices: {error}") from error


def _devices(kind: Kind) -> tuple[AudioDevice, ...]:
    every = [device["name"] for device in sd.query_devices()]
    # Devices with the same name cannot be told apart: the first one is used.
    names = dict.fromkeys(device["name"] for device in _listed(kind))
    return tuple(AudioDevice(name, _title(name, every)) for name in names)


def _listed(kind: Kind) -> list[dict]:
    """Every device is there once for each interface of Windows, such as WASAPI.

    Only the default one, MME, is used: it converts any sample rate.
    """
    return [
        device
        for device in sd.query_devices()
        if device["hostapi"] == sd.default.hostapi
        and device[f"max_{kind}_channels"] > 0
        and not device["name"].endswith(MAPPER_SUFFIXES)
    ]


def _title(name: str, every: list[str]) -> str:
    if len(name) < MME_NAME_LENGTH:
        return name
    # The other interfaces know the whole name.
    full = {other for other in every if other.startswith(name) and other != name}
    return full.pop() if len(full) == 1 else name
