"""Connects the button, the microphone, the engineer and the voice."""

import itertools
import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .commands import Command
from .config import Config
from .engineer.engineer import Engineer
from .engineer.results import Result
from .game.client import Client
from .game.telemetry import TelemetryReader
from .input.push_to_talk import PushToTalk
from .intents.parser import Parser
from .locales import load_locale
from .responses import Responder
from .speech.audio import Audio, SpeechError
from .speech.player import Player
from .speech.recognizer import Recognition, Recognizer
from .speech.recorder import Recorder
from .speech.synthesizer import Synthesizer

POLL_SECONDS = 0.2
MIN_RECORDING_SECONDS = 0.3  # Anything shorter is an accidental press.

# In development the models are in the root of the repository.
MODELS_PATH = Path(__file__).parents[2] / "models"

_log = logging.getLogger(__name__)


class _Recorder(Protocol):
    def prepare(self) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> Audio: ...
    def close(self) -> None: ...


class _Recognizer(Protocol):
    def recognize(self, audio: Audio) -> Recognition: ...


class _Engineer(Protocol):
    def poll(self) -> None: ...
    def execute(self, command: Command) -> Result: ...


class _Synthesizer(Protocol):
    def synthesize(self, text: str) -> Audio: ...


class _Player(Protocol):
    def play(self, audio: Audio, interrupted: Callable[[], bool]) -> None: ...


@dataclass(frozen=True)
class _Request:
    press: int  # Which press of the button it belongs to.
    audio: Audio | None  # None if the microphone has failed.


class App:
    """Three threads keep slow work apart.

    - recording follows the button, so that speech is never missed because an
      earlier command is still being carried out;
    - answering recognizes, executes and speaks, one request at a time;
    - polling follows the race.

    A new press silences the reply to the previous one.
    """

    def __init__(
        self,
        recorder: _Recorder,
        recognizer: _Recognizer,
        parser: Parser,
        engineer: _Engineer,
        responder: Responder,
        synthesizer: _Synthesizer,
        player: _Player,
    ) -> None:
        self._recorder = recorder
        self._recognizer = recognizer
        self._parser = parser
        self._engineer = engineer
        self._responder = responder
        self._synthesizer = synthesizer
        self._player = player

        self._press_numbers = itertools.count(1)
        self._last_press = 0
        self._stopping = threading.Event()
        # The number of a press, or None for a release.
        self._button: queue.SimpleQueue[int | None] = queue.SimpleQueue()
        self._requests: queue.SimpleQueue[_Request | None] = queue.SimpleQueue()
        self._recording = threading.Thread(target=self._record, name="recording")
        self._answering = threading.Thread(target=self._answer, name="answering")
        self._polling = threading.Thread(target=self._poll, name="polling")

    def on_press(self) -> None:
        """Returns at once, like `on_release`. They must come in pairs."""
        self._last_press = next(self._press_numbers)
        self._button.put(self._last_press)

    def on_release(self) -> None:
        self._button.put(None)

    def start(self) -> None:
        for thread in (self._recording, self._answering, self._polling):
            thread.start()

    def stop(self) -> None:
        """Finish the command in progress, silence the voice and stop.

        The button must have been released and must not be used any more.
        """
        self._stopping.set()
        self._button.put(0)
        self._recording.join()
        self._requests.put(None)
        self._answering.join()
        self._polling.join()

    def _record(self) -> None:
        try:
            # Opening the microphone for the first time can take seconds.
            self._recorder.prepare()
        except SpeechError as error:
            _log.warning("%s", error)
        press = 0
        failed = False
        while (event := self._button.get()) != 0:
            try:
                if event is not None:
                    press, failed = event, False
                    self._recorder.start()
                elif not failed:
                    self._requests.put(_Request(press, self._recorder.stop()))
            except Exception:
                _log.exception("Recording failed")
                failed = True
                self._requests.put(_Request(press, None))
        self._recorder.close()

    def _answer(self) -> None:
        while (request := self._requests.get()) is not None:
            if self._stopping.is_set():
                continue  # Do not start changing anything while closing.
            try:
                reply = self._reply(request)
                if reply is not None and not self._is_outdated(request):
                    _log.info("Reply: %s", reply)
                    self._player.play(
                        self._synthesizer.synthesize(reply),
                        lambda request=request: self._is_outdated(request),
                    )
            except Exception:
                _log.exception("Answering failed")

    def _reply(self, request: _Request) -> str | None:
        """Carry out the request. Returns None if there is nothing to say."""
        if request.audio is None:
            return self._responder.microphone_failed()
        if request.audio.duration < MIN_RECORDING_SECONDS:
            return None
        started = time.perf_counter()
        text = self._recognizer.recognize(request.audio).text
        command = self._parser.parse(text)
        _log.info("Heard: %r, command: %s", text, command)
        if command is None:
            return self._responder.not_understood()
        result = self._engineer.execute(command)
        _log.info("Result: %s, %.2f s", result, time.perf_counter() - started)
        return self._responder.describe(result)

    def _is_outdated(self, request: _Request) -> bool:
        return self._stopping.is_set() or request.press != self._last_press

    def _poll(self) -> None:
        while not self._stopping.wait(POLL_SECONDS):
            try:
                self._engineer.poll()
            except Exception:
                _log.exception("Following the race failed")


def run(config: Config) -> None:
    """Run until interrupted with Ctrl+C.

    Raises SpeechError if a model is missing and InputUnavailableError if the
    button cannot be watched.
    """
    if config.push_to_talk is None:
        raise ValueError("No push-to-talk button has been chosen")
    app = create_app(config.language, Engineer(Client(), TelemetryReader()))
    button = PushToTalk(config.push_to_talk, app.on_press, app.on_release)
    app.start()
    try:
        button.start()
        _log.info("Ready. Hold %s and speak. Ctrl+C to quit.", config.push_to_talk)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        button.stop()
        app.stop()


def create_app(language: str, engineer: _Engineer) -> App:
    """Load the models for a language. Raises SpeechError if one is missing."""
    locale = load_locale(language)
    return App(
        Recorder(),
        Recognizer(MODELS_PATH / locale.recognition_model, locale.vocabulary),
        Parser(locale),
        engineer,
        Responder(locale),
        Synthesizer(MODELS_PATH / f"{locale.voice}.onnx"),
        Player(),
    )
