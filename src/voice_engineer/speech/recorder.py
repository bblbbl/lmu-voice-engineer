"""Microphone capture for push-to-talk."""

import sounddevice as sd

from .audio import BYTES_PER_SAMPLE, Audio, AudioDeviceError
from .devices import device_index

SAMPLE_RATE = 16_000
DEFAULT_MAX_SECONDS = 15.0


class Recorder:
    """Records between `start` and `stop`; the microphone is off otherwise.

    Recording ends by itself after `max_seconds`, in case the button gets stuck.
    Call all methods from the same thread, but not from the one that detects
    button presses: opening an audio device can block.
    """

    def __init__(
        self,
        device: str | None = None,  # A name, None for the default microphone.
        max_seconds: float = DEFAULT_MAX_SECONDS,
    ) -> None:
        self._device = device
        self._max_bytes = int(max_seconds * SAMPLE_RATE) * BYTES_PER_SAMPLE
        self._stream: sd.RawInputStream | None = None
        self._recording = False
        self._buffer = bytearray()

    def set_device(self, device: str | None) -> None:
        self.close()
        self._device = device

    def prepare(self) -> None:
        """Open the device without capturing, so that `start` is faster.

        Optional: `start` opens the device itself when needed.
        """
        if self._stream is not None:
            return
        device = device_index(self._device, "input")
        try:
            self._stream = sd.RawInputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                device=device,
                latency="low",
                callback=self._on_audio,
            )
        # sounddevice raises ValueError for some unsuitable devices.
        except (sd.PortAudioError, ValueError) as error:
            raise AudioDeviceError(f"Cannot open the microphone: {error}") from error

    def start(self) -> None:
        """Start capturing. Does nothing if already recording."""
        if self._recording:
            return
        self.prepare()
        self._buffer.clear()
        try:
            self._stream.start()
        except sd.PortAudioError as error:
            self.close()
            raise AudioDeviceError(f"Cannot start the microphone: {error}") from error
        self._recording = True

    def stop(self) -> Audio:
        """Stop capturing and return the recording, empty if there is none."""
        if not self._recording:
            return Audio(b"", SAMPLE_RATE)
        self._recording = False
        try:
            # Returns only after the last callback has finished.
            self._stream.stop()
        except sd.PortAudioError as error:
            self.close()
            raise AudioDeviceError(f"The microphone has failed: {error}") from error
        return Audio(bytes(self._buffer), SAMPLE_RATE)

    def close(self) -> None:
        """Release the device. It is opened again when next needed."""
        self._recording = False
        if self._stream is not None:
            self._stream.close()
            self._stream = None

    def _on_audio(self, data, frames, time, status) -> None:
        # Runs on the audio thread: only copy the data, which is valid only
        # during this call.
        room = self._max_bytes - len(self._buffer)
        self._buffer.extend(bytes(data)[:room])
        if len(self._buffer) >= self._max_bytes:
            raise sd.CallbackStop
