"""Types shared by the modules of the speech package."""

from dataclasses import dataclass

BYTES_PER_SAMPLE = 2
UNKNOWN_WORD = "[unk]"


class SpeechError(Exception):
    """Base class for all errors raised by the speech package."""


class AudioDeviceError(SpeechError):
    """The microphone or the output device is missing or has failed."""


class ModelError(SpeechError):
    """A recognition model or a voice is missing or cannot be loaded."""


@dataclass(frozen=True)
class Audio:
    """Mono 16-bit signed PCM in native byte order."""

    pcm: bytes
    sample_rate: int

    @property
    def duration(self) -> float:
        """Length in seconds."""
        return len(self.pcm) / BYTES_PER_SAMPLE / self.sample_rate
