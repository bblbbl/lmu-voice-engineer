"""Audio playback."""

import logging
from collections.abc import Callable

import sounddevice as sd

from .audio import BYTES_PER_SAMPLE, Audio, AudioDeviceError
from .devices import device_index

CHUNK_SECONDS = 0.05

_log = logging.getLogger(__name__)


class Player:
    """`device` is a name, None for the default device."""

    def __init__(self, device: str | None = None) -> None:
        self._device = device

    def set_device(self, device: str | None) -> None:
        """Do not call it during `play`."""
        self._device = device

    def play(self, audio: Audio, interrupted: Callable[[], bool]) -> None:
        """Play to the end, or until `interrupted` returns true. Blocks."""
        chunk = max(1, int(audio.sample_rate * CHUNK_SECONDS)) * BYTES_PER_SAMPLE
        try:
            # Opened every time, as the device may have been changed.
            # Leaving the block discards whatever has not been played yet.
            with sd.RawOutputStream(
                samplerate=audio.sample_rate,
                channels=1,
                dtype="int16",
                device=self._find_device(),
                latency="low",
            ) as stream:
                for start in range(0, len(audio.pcm), chunk):
                    if interrupted():
                        stream.abort()
                        return
                    stream.write(audio.pcm[start : start + chunk])
                stream.stop()  # Waits for the buffered sound to finish.
        except (sd.PortAudioError, ValueError) as error:
            raise AudioDeviceError(f"Cannot play audio: {error}") from error

    def _find_device(self) -> int | None:
        try:
            return device_index(self._device, "output")
        except AudioDeviceError as error:
            # Better another device than no reply at all.
            _log.warning("%s. Using the default one", error)
            return None
