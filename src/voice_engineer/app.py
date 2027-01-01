"""Connects the button, the microphone, the engineer and the voice."""

import itertools
import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .commands import Command
from .config import Config
from .engineer.results import Failed, Result
from .intents.parser import Parser
from .locales import load_locale
from .responses import Responder
from .speech.audio import Audio, SpeechError
from .speech.devices import refresh as refresh_devices
from .speech.models import Progress, ensure_models, models_folder, print_progress
from .speech.player import Player
from .speech.recognizer import Recognition, Recognizer
from .speech.recorder import Recorder
from .speech.synthesizer import Synthesizer
from .status import Status, StatusTracker

POLL_SECONDS = 0.2
MIN_RECORDING_SECONDS = 0.3  # Anything shorter is an accidental press.

_log = logging.getLogger(__name__)


class _Recorder(Protocol):
    def set_device(self, device: str | None) -> None: ...
    def prepare(self) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> Audio: ...
    def close(self) -> None: ...


class _Recognizer(Protocol):
    def recognize(self, audio: Audio) -> Recognition: ...


class _Engineer(Protocol):
    def poll(self) -> bool: ...
    def execute(self, command: Command) -> Result: ...


class _Synthesizer(Protocol):
    def synthesize(self, text: str) -> Audio: ...


class _Player(Protocol):
    def set_device(self, device: str | None) -> None: ...
    def play(self, audio: Audio, interrupted: Callable[[], bool]) -> None: ...


@dataclass(frozen=True)
class _Request:
    press: int  # Which press of the button it belongs to.
    audio: Audio | None  # None if the microphone has failed.


@dataclass(frozen=True)
class _AudioChange:
    microphone: str | None
    speaker: str | None
    done: threading.Event


@dataclass(frozen=True)
class _Outcome:
    success: bool
    heard: str | None
    reply: str
    written_reply: str  # The same for the window.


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
        writer: Responder,
        synthesizer: _Synthesizer,
        player: _Player,
        on_status: Callable[[Status], None] = lambda status: None,
        refresh_devices: Callable[[], None] = refresh_devices,
    ) -> None:
        self._recorder = recorder
        self._recognizer = recognizer
        self._parser = parser
        self._engineer = engineer
        self._responder = responder
        self._writer = writer
        self._synthesizer = synthesizer
        self._player = player
        self._status = StatusTracker(on_status)
        self._refresh_devices = refresh_devices
        self._playing = threading.Lock()  # Devices cannot be refreshed meanwhile.

        self._press_numbers = itertools.count(1)
        self._last_press = 0
        self._stopping = threading.Event()
        # The number of a press, None for a release, or a change between them.
        self._button: queue.SimpleQueue[int | _AudioChange | None] = queue.SimpleQueue()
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

    def set_audio(self, microphone: str | None, speaker: str | None) -> None:
        """Use these devices, None for the default ones, and look for new ones.

        Blocks until a reply in progress has been spoken. The app must be running
        and the button must be released. A microphone that does not work is
        reported in the status.
        """
        change = _AudioChange(microphone, speaker, threading.Event())
        self._button.put(change)
        change.done.wait()

    def start(self) -> None:
        self._status.start()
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
        # Opening the microphone for the first time can take seconds.
        works = self._prepare_microphone()
        press = 0
        while (event := self._button.get()) != 0:
            if isinstance(event, _AudioChange):
                works = self._change_audio(event)
                continue
            try:
                if event is not None:
                    press = event
                    if not works:
                        self._find_devices()  # It may have been connected again.
                    self._recorder.start()
                    works = True
                    self._status.microphone(True)
                    self._status.listening(press)
                elif works:
                    audio = self._recorder.stop()
                    self._status.processing(press)
                    self._requests.put(_Request(press, audio))
            except Exception:
                _log.exception("Recording failed")
                works = False
                self._status.microphone(False)
                self._status.processing(press)
                self._requests.put(_Request(press, None))
        self._recorder.close()

    def _prepare_microphone(self) -> bool:
        """Returns whether it works."""
        try:
            self._recorder.prepare()
        except SpeechError as error:
            _log.warning("%s", error)
            self._status.microphone(False)
            return False
        self._status.microphone(True)
        return True

    def _change_audio(self, change: _AudioChange) -> bool:
        """Returns whether the microphone works."""
        try:
            self._recorder.set_device(change.microphone)
            with self._playing:
                self._player.set_device(change.speaker)
            self._find_devices()
            return self._prepare_microphone()
        except Exception:
            _log.exception("Changing the audio devices failed")
            self._status.microphone(False)
            return False
        finally:
            change.done.set()

    def _find_devices(self) -> None:
        self._recorder.close()
        with self._playing:
            self._refresh_devices()

    def _answer(self) -> None:
        while (request := self._requests.get()) is not None:
            if self._stopping.is_set():
                continue  # Do not start changing anything while closing.
            try:
                outcome = self._carry_out(request)
            except Exception:
                _log.exception("Carrying out the request failed")
                self._status.finished(request.press, False, None, None)
                self._status.replied(request.press)
                continue
            if outcome is None:
                self._status.ignored(request.press)
                continue
            self._status.finished(
                request.press, outcome.success, outcome.heard, outcome.written_reply
            )
            try:
                if not self._is_outdated(request):
                    self._say(outcome.reply, request)
            except Exception:
                _log.exception("Speaking failed")
            self._status.replied(request.press)

    def _say(self, reply: str, request: _Request) -> None:
        _log.info("Reply: %s", reply)
        audio = self._synthesizer.synthesize(reply)
        with self._playing:
            self._player.play(audio, lambda: self._is_outdated(request))

    def _carry_out(self, request: _Request) -> _Outcome | None:
        """Returns None if the press was accidental."""
        if request.audio is None:
            reply = self._responder.microphone_failed()
            return _Outcome(False, None, reply, reply)
        if request.audio.duration < MIN_RECORDING_SECONDS:
            return None
        started = time.perf_counter()
        text = self._recognizer.recognize(request.audio).text
        command = self._parser.parse(text)
        _log.info("Heard: %r, command: %s", text, command)
        if command is None:
            reply = self._responder.not_understood()
            return _Outcome(False, text, reply, reply)
        result = self._engineer.execute(command)
        _log.info("Result: %s, %.2f s", result, time.perf_counter() - started)
        success = not isinstance(result, Failed)
        return _Outcome(
            success,
            text,
            self._responder.describe(result),
            self._writer.describe(result),
        )

    def _is_outdated(self, request: _Request) -> bool:
        return self._stopping.is_set() or request.press != self._last_press

    def _poll(self) -> None:
        while not self._stopping.wait(POLL_SECONDS):
            try:
                self._status.game(self._engineer.poll())
            except Exception:
                _log.exception("Following the race failed")
            self._status.tick()


def create_app(
    config: Config,
    language: str,
    engineer: _Engineer,
    on_status: Callable[[Status], None],
    on_progress: Progress = print_progress,
) -> App:
    """Load the models for a language, downloading them if necessary.

    `language` may differ from the one in `config`, which is not changed.

    Raises SpeechError if that fails.
    """
    locale = load_locale(language)
    models = models_folder()
    ensure_models(locale, models, on_progress)
    return App(
        Recorder(config.microphone),
        Recognizer(models / locale.recognition_model, locale.vocabulary),
        Parser(locale),
        engineer,
        Responder(locale),
        Responder(locale, written=True),
        Synthesizer(models / f"{locale.voice}.onnx"),
        Player(config.speaker),
        on_status,
    )
