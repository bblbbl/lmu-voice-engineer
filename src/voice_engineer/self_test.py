"""Checks that the program is complete, without the game or a microphone.

Meant for a packaged program, where a library or a data file may be missing.
"""

import logging

import numpy as np
import sounddevice as sd
from PySide6.QtWidgets import QApplication

from .input import InputUnavailableError, open_devices
from .intents.parser import Parser
from .locales import load_locale
from .speech.audio import Audio
from .speech.devices import refresh
from .speech.models import ensure_models, models_folder
from .speech.recognizer import Recognizer
from .speech.recorder import SAMPLE_RATE
from .speech.synthesizer import Synthesizer
from .ui.icons import app_icon

_log = logging.getLogger(__name__)


class SelfTestError(Exception):
    """Something does not work."""


def run(language: str) -> None:
    """Raises SelfTestError or whatever the broken part raises."""
    _check_window()
    refresh()
    _log.info("Audio devices: %s", len(sd.query_devices()))
    try:
        open_devices().close()
    except InputUnavailableError as error:
        _log.warning("Buttons cannot be read: %s", error)
    _check_speech(language)
    _log.info("The self-test has passed")


def _check_window() -> None:
    qt = QApplication.instance() or QApplication([])
    if app_icon().isNull():
        raise SelfTestError("The icon is missing")
    _log.info("Qt works: %s", qt.platformName())


def _check_speech(language: str) -> None:
    """Say a command and recognize it."""
    locale = load_locale(language)
    models = models_folder()
    ensure_models(locale, models)
    parser = Parser(locale)
    phrase = locale.examples[0].phrase

    spoken = Synthesizer(models / f"{locale.voice}.onnx").synthesize(phrase)
    recognizer = Recognizer(models / locale.recognition_model, locale.vocabulary)
    heard = recognizer.recognize(_resample(spoken, SAMPLE_RATE)).text
    # The console may not be able to show Russian.
    _log.info("Said %a, heard %a", phrase, heard)
    if parser.parse(heard) != parser.parse(phrase):
        raise SelfTestError("The command has not been recognized")


def _resample(audio: Audio, sample_rate: int) -> Audio:
    """Good enough for a test, not for listening."""
    samples = np.frombuffer(audio.pcm, np.int16)
    times = np.arange(int(audio.duration * sample_rate)) / sample_rate
    resampled = np.interp(times * audio.sample_rate, np.arange(len(samples)), samples)
    return Audio(resampled.astype(np.int16).tobytes(), sample_rate)
