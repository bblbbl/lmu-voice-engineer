"""Audio playback."""

import threading

import sounddevice as sd

from .audio import BYTES_PER_SAMPLE, Audio, AudioDeviceError

CHUNK_SECONDS = 0.05


class Player:
    def __init__(self, device: int | str | None = None) -> None:
        self._device = device
        self._interrupted = threading.Event()

    def play(self, audio: Audio) -> None:
        """Play to the end, blocking until done or until `stop` is called."""
        self._interrupted.clear()
        chunk = max(1, int(audio.sample_rate * CHUNK_SECONDS)) * BYTES_PER_SAMPLE
        try:
            # Opened every time so that a change of the device is picked up.
            # Leaving the block discards whatever has not been played yet.
            with sd.RawOutputStream(
                samplerate=audio.sample_rate,
                channels=1,
                dtype="int16",
                device=self._device,
                latency="low",
            ) as stream:
                for start in range(0, len(audio.pcm), chunk):
                    if self._interrupted.is_set():
                        stream.abort()
                        return
                    stream.write(audio.pcm[start : start + chunk])
                stream.stop()  # Waits for the buffered sound to finish.
        except (sd.PortAudioError, ValueError) as error:
            raise AudioDeviceError(f"Cannot play audio: {error}") from error

    def stop(self) -> None:
        """Interrupt `play`. Meant to be called from another thread."""
        self._interrupted.set()
