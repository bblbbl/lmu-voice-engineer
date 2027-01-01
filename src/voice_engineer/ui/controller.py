"""Runs the assistant for the window without ever blocking it."""

import logging
import queue
import threading
from collections.abc import Callable
from enum import Enum, auto
from typing import Protocol

from PySide6.QtCore import QObject, Signal

from ..input.bindings import Binding
from ..speech.devices import AudioDevices
from ..speech.models import Progress
from ..status import Status

BIND_TIMEOUT = 15.0

_log = logging.getLogger(__name__)


class Assistant(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def set_language(self, language: str) -> None: ...
    def audio_devices(self) -> AudioDevices: ...
    def set_audio(self, microphone: str | None, speaker: str | None) -> None: ...
    def choose_button(
        self, timeout: float, cancelled: Callable[[], bool]
    ) -> Binding | None: ...


# Called on the worker thread: importing the speech libraries is slow.
CreateAssistant = Callable[[Callable[[Status], None], Progress], Assistant]


class Task(Enum):
    LOADING = auto()
    CHOOSING_BUTTON = auto()
    CHANGING_AUDIO = auto()


class _Closing(Exception):
    """Interrupts a download."""


class Controller(QObject):
    """Its signals arrive on the thread of the window.

    Tasks are carried out one by one on a worker thread. Each one ends with
    `finished`, preceded by `failed` if something went wrong.
    """

    status_changed = Signal(object)  # Status
    progress = Signal(int, int)  # Bytes received and in total.
    started = Signal(object)  # Task
    failed = Signal(object)  # Exception
    devices_found = Signal(object)  # AudioDevices
    button_unchanged = Signal()  # Nothing was pressed in time.
    finished = Signal(bool)  # Whether the assistant is running.
    closed = Signal()

    def __init__(self, create_assistant: CreateAssistant) -> None:
        super().__init__()
        self._create_assistant = create_assistant
        self._assistant: Assistant | None = None  # Used only by the worker.
        self._running = False
        self._tasks: queue.SimpleQueue[tuple[Task, Callable] | None] = (
            queue.SimpleQueue()
        )
        self._cancelled = threading.Event()
        self._closing = threading.Event()
        # A daemon, so that a stalled download cannot keep the program alive.
        self._worker = threading.Thread(target=self._work, name="tasks", daemon=True)
        self._worker.start()

    def start(self) -> None:
        self._tasks.put((Task.LOADING, lambda assistant: None))

    def set_language(self, language: str) -> None:
        self._tasks.put(
            (Task.LOADING, lambda assistant: assistant.set_language(language))
        )

    def set_audio(self, microphone: str | None, speaker: str | None) -> None:
        """Also looks for new devices."""
        self._tasks.put(
            (
                Task.CHANGING_AUDIO,
                lambda assistant: assistant.set_audio(microphone, speaker),
            )
        )

    def choose_button(self) -> None:
        self._cancelled.clear()
        self._tasks.put((Task.CHOOSING_BUTTON, self._choose_button))

    def cancel(self) -> None:
        """Stop waiting for a button."""
        self._cancelled.set()

    def close(self) -> None:
        """Stop the assistant. `closed` tells when it is done."""
        self._closing.set()
        self._cancelled.set()
        self._tasks.put(None)

    def _work(self) -> None:
        while (item := self._tasks.get()) is not None:
            if self._closing.is_set():
                continue
            task, carry_out = item
            self.started.emit(task)
            try:
                if self._assistant is None:
                    self._assistant = self._create_assistant(
                        self.status_changed.emit, self._on_progress
                    )
                carry_out(self._assistant)
                # Does nothing if it is running. Otherwise an earlier start has
                # failed, and the change may have helped.
                self._assistant.start()
                self._running = True
                self.devices_found.emit(self._assistant.audio_devices())
            except _Closing:
                continue
            except Exception as error:
                _log.exception("The task has failed: %s", task.name)
                self.failed.emit(error)
            self.finished.emit(self._running)
        try:
            if self._assistant is not None:
                self._assistant.stop()
        except Exception:
            _log.exception("Stopping failed")
        finally:
            self.closed.emit()

    def _choose_button(self, assistant: Assistant) -> None:
        binding = assistant.choose_button(BIND_TIMEOUT, self._cancelled.is_set)
        if binding is None and not self._cancelled.is_set():
            self.button_unchanged.emit()

    def _on_progress(self, received: int, total: int) -> None:
        if self._closing.is_set():
            raise _Closing
        self.progress.emit(received, total)
