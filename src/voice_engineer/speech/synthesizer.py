"""Offline text to speech with Piper."""

import json
from pathlib import Path

import onnxruntime
from piper_tts import PiperConfig, PiperVoice

from .audio import BYTES_PER_SAMPLE, Audio, ModelError, SpeechError

SENTENCE_PAUSE_SECONDS = 0.2


class Synthesizer:
    """Speaks one language, defined by the voice.

    `voice_path` is the `.onnx` file; its `.onnx.json` config must be next to it.

    Creating an instance loads the voice, which is slow: do it once at startup.
    """

    def __init__(self, voice_path: str | Path) -> None:
        # By default onnxruntime takes every core, which could make the game
        # stutter, and keeps its threads spinning after the work is done.
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        try:
            config = json.loads(Path(f"{voice_path}.json").read_text("utf-8"))
            self._voice = PiperVoice(
                config=PiperConfig.from_dict(config),
                session=onnxruntime.InferenceSession(
                    str(voice_path),
                    sess_options=options,
                    providers=["CPUExecutionProvider"],
                ),
            )
        # onnxruntime errors share no base class narrower than Exception.
        except Exception as error:
            raise ModelError(f"Cannot load the voice {voice_path}: {error}") from error

    def synthesize(self, text: str) -> Audio:
        """Turn text into audio. Blocks while computing."""
        sample_rate = self._voice.config.sample_rate
        pause = bytes(int(sample_rate * SENTENCE_PAUSE_SECONDS) * BYTES_PER_SAMPLE)
        try:
            sentences = [c.audio_int16_bytes for c in self._voice.synthesize(text)]
        except Exception as error:
            raise SpeechError(f"Speech synthesis failed: {error}") from error
        return Audio(pause.join(sentences), sample_rate)
