"""Offline speech recognition with Vosk."""

import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import vosk

from .audio import Audio, ModelError, SpeechError
from .recorder import SAMPLE_RATE

UNKNOWN_WORD = "[unk]"

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Word:
    text: str
    confidence: float  # From 0 to 1.


@dataclass(frozen=True)
class Recognition:
    """Recognized words; empty if nothing was heard."""

    words: tuple[Word, ...]

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)

    @property
    def confidence(self) -> float:
        """Confidence of the least certain word.

        Zero if nothing was heard or a word is outside the vocabulary.
        """
        if any(word.text == UNKNOWN_WORD for word in self.words):
            return 0.0
        return min((word.confidence for word in self.words), default=0.0)


class Recognizer:
    """Recognizes one language, defined by the model.

    With a `vocabulary` only its words can be recognized, and anything else is
    reported as `UNKNOWN_WORD`. Write the words in lower case.

    Creating an instance loads the model, which is slow: do it once at startup.
    Do not share an instance between threads.
    """

    def __init__(
        self, model_path: str | Path, vocabulary: Iterable[str] | None = None
    ) -> None:
        if not Path(model_path).is_dir():
            raise ModelError(f"No speech recognition model at {model_path}")
        vosk.SetLogLevel(-1)
        # Vosk raises bare Exception.
        try:
            model = vosk.Model(str(model_path))
        except Exception as error:
            raise ModelError(f"Cannot load the model at {model_path}") from error

        if vocabulary is None:
            self._recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE)
        else:
            words = sorted({word for entry in vocabulary for word in entry.split()})
            # Vosk silently ignores words the model does not know.
            missing = [w for w in words if model.vosk_model_find_word(w) < 0]
            if missing:
                _log.warning("Words unknown to the model: %s", ", ".join(missing))
            grammar = json.dumps([*words, UNKNOWN_WORD], ensure_ascii=False)
            self._recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE, grammar)
        self._recognizer.SetWords(True)

    def recognize(self, audio: Audio) -> Recognition:
        """Recognize a whole recording. Blocks while computing."""
        if audio.sample_rate != SAMPLE_RATE:
            raise ValueError(f"Expected {SAMPLE_RATE} Hz, got {audio.sample_rate}")
        self._recognizer.Reset()
        try:
            self._recognizer.AcceptWaveform(audio.pcm)
        except Exception as error:
            raise SpeechError("Speech recognition failed") from error
        result = json.loads(self._recognizer.FinalResult())
        return Recognition(
            tuple(Word(w["word"], w["conf"]) for w in result.get("result", []))
        )
