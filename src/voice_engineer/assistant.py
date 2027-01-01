"""The running assistant, whose settings can be changed without a restart."""

import logging
import threading
import time
from collections.abc import Callable

from .app import App, create_app
from .config import Config
from .engineer.engineer import Engineer
from .game.client import Client
from .game.telemetry import TelemetryReader
from .input import open_devices as open_system_devices
from .input.bindings import Binding
from .input.devices import InputDevices
from .input.push_to_talk import PushToTalk, detect_binding
from .speech.devices import AudioDevices, audio_devices, refresh
from .speech.models import Progress, print_progress
from .status import Status

_log = logging.getLogger(__name__)


class Assistant:
    """Keeps the settings, the button and the app together.

    The engineer outlives changes of settings, so that the consumption measured
    during the race is not lost.

    The methods block, for minutes if models have to be downloaded, so do not
    call them from the thread of the window. Calls from several threads are
    carried out one by one. `on_status` is called on other threads and must
    return at once.
    """

    def __init__(
        self,
        config: Config,
        save: Callable[[Config], None],
        on_status: Callable[[Status], None] = lambda status: None,
        on_progress: Progress = print_progress,
        *,
        engineer: Engineer | None = None,
        create_app: Callable[..., App] = create_app,
        open_devices: Callable[[], InputDevices] = open_system_devices,
    ) -> None:
        self._config = config
        self._save = save
        self._on_status = on_status
        self._on_progress = on_progress
        self._engineer = engineer or Engineer(Client(), TelemetryReader())
        self._create_app = create_app
        self._open_devices = open_devices
        self._lock = threading.Lock()
        self._app: App | None = None
        self._button: PushToTalk | None = None

    def start(self) -> None:
        """Without a push-to-talk button it starts too, but cannot be talked to.

        Raises SpeechError if a model cannot be loaded and InputUnavailableError
        if the button cannot be watched. Nothing is left running then.
        """
        with self._lock:
            if self._app is not None:
                return
            self._app = self._load(self._config.language)
            self._app.start()
            try:
                self._watch_button()
            except Exception:
                self._stop()
                raise

    def stop(self) -> None:
        """Finish the command in progress and stop."""
        with self._lock:
            self._stop()

    def set_language(self, language: str) -> None:
        """Switch and remember the language.

        Raises SpeechError if its models cannot be loaded; the assistant then
        goes on in the old language. It keeps working while they are loading.
        """
        with self._lock:
            if self._app is not None:
                if language == self._config.language:
                    return
                app = self._load(language)
                self._release_button()
                self._app.stop()
                self._app = app
                app.start()
            self._config.language = language
            try:
                self._save(self._config)
            finally:
                self._watch_button()

    def audio_devices(self) -> AudioDevices:
        """Those found at the start or by the latest `set_audio`."""
        return audio_devices()

    def set_audio(self, microphone: str | None, speaker: str | None) -> None:
        """Switch to these devices and remember them, None for the default ones.

        Also finds devices that have been connected since the start, so it is
        useful without a change too.
        """
        with self._lock:
            self._release_button()
            try:
                if self._app is None:
                    refresh()
                else:
                    self._app.set_audio(microphone, speaker)
                if (microphone, speaker) != (
                    self._config.microphone,
                    self._config.speaker,
                ):
                    self._config.microphone = microphone
                    self._config.speaker = speaker
                    self._save(self._config)
            finally:
                self._watch_button()

    def choose_button(
        self, timeout: float, cancelled: Callable[[], bool] = lambda: False
    ) -> Binding | None:
        """Wait for a press, then use and remember that button.

        Returns None and keeps the old button if nothing is pressed in time or
        `cancelled` returns true. Push-to-talk does not work while waiting.
        Raises InputUnavailableError.
        """
        with self._lock:
            self._release_button()
            try:
                devices = self._open_devices()
                try:
                    binding = detect_binding(devices, timeout, cancelled)
                finally:
                    devices.close()
                if binding is not None:
                    self._config.push_to_talk = binding
                    self._save(self._config)
            finally:
                self._watch_button()
            return binding

    def _load(self, language: str) -> App:
        return self._create_app(
            self._config,
            language,
            self._engineer,
            self._on_status,
            self._on_progress,
        )

    def _watch_button(self) -> None:
        if self._app is None or self._config.push_to_talk is None:
            return
        button = PushToTalk(
            self._config.push_to_talk,
            self._app.on_press,
            self._app.on_release,
            self._open_devices,
        )
        button.start()
        self._button = button

    def _release_button(self) -> None:
        if self._button is not None:
            self._button.stop()
            self._button = None

    def _stop(self) -> None:
        self._release_button()
        if self._app is not None:
            self._app.stop()
            self._app = None


def run(config: Config, save: Callable[[Config], None]) -> None:
    """Run in the console until interrupted with Ctrl+C.

    Raises SpeechError if a model cannot be loaded and InputUnavailableError if
    the button cannot be watched.
    """
    if config.push_to_talk is None:
        raise ValueError("No push-to-talk button has been chosen")
    assistant = Assistant(
        config, save, lambda status: _log.info("Status: %s", status.state.name)
    )
    try:
        assistant.start()
        _log.info("Ready. Hold %s and speak. Ctrl+C to quit.", config.push_to_talk)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        assistant.stop()
