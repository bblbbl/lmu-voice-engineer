"""What the assistant is doing now, for the window and the overlay."""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto

RESULT_SECONDS = 2.0  # How long the outcome is shown after the reply.
# Telemetry can be missing for a moment while the game is updating it.
GAME_LOST_SECONDS = 1.0

_log = logging.getLogger(__name__)


class State(Enum):
    NOT_READY = auto()  # See Status.problems.
    WAITING = auto()
    LISTENING = auto()  # The microphone is on.
    PROCESSING = auto()
    SUCCESS = auto()  # The game has confirmed the change.
    FAILURE = auto()  # Not understood or not carried out.


class Problem(Enum):
    GAME = auto()  # Closed, or the driver is not in a car.
    MICROPHONE = auto()


@dataclass(frozen=True)
class Status:
    state: State
    problems: frozenset[Problem] = frozenset()  # Whatever the state is.
    heard: str | None = None  # The latest request, None until it is recognized.
    reply: str | None = None


class StatusTracker:
    """Turns events from several threads into a single status.

    Requests are told apart by the number of the button press: whatever happens
    to an older one is ignored once a newer one has begun.

    `on_change` is called on the thread of the event, in order. It must return
    at once and must not call the tracker.
    """

    def __init__(
        self,
        on_change: Callable[[Status], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._on_change = on_change
        self._clock = clock
        self._lock = threading.Lock()
        self._press = 0
        self._active: State | None = None  # None between requests.
        self._expires: float | None = None
        self._heard: str | None = None
        self._reply: str | None = None
        self._problems = {Problem.GAME}  # Until the game is seen.
        self._game_seen = float("-inf")
        self._published: Status | None = None

    def start(self) -> None:
        """Report the initial status."""
        with self._lock:
            self._publish()

    def listening(self, press: int) -> None:
        self._advance(press, State.LISTENING)

    def processing(self, press: int) -> None:
        self._advance(press, State.PROCESSING)

    def ignored(self, press: int) -> None:
        """The press was accidental."""
        self._advance(press, None)

    def finished(
        self, press: int, success: bool, heard: str | None, reply: str | None
    ) -> None:
        """The outcome is known. It is shown until some time after `replied`."""
        state = State.SUCCESS if success else State.FAILURE
        self._advance(press, state, heard, reply)

    def replied(self, press: int) -> None:
        """The reply has been spoken, or could not be."""
        with self._lock:
            if press == self._press:
                self._expires = self._clock() + RESULT_SECONDS

    def microphone(self, works: bool) -> None:
        with self._lock:
            self._set_problem(Problem.MICROPHONE, not works)
            self._publish()

    def game(self, in_car: bool) -> None:
        with self._lock:
            now = self._clock()
            if in_car:
                self._game_seen = now
            lost = now - self._game_seen >= GAME_LOST_SECONDS
            self._set_problem(Problem.GAME, lost)
            self._publish()

    def tick(self) -> None:
        """Stop showing an old outcome. Call several times a second."""
        with self._lock:
            if self._expires is not None and self._clock() >= self._expires:
                self._active = self._expires = None
                self._publish()

    def _advance(
        self,
        press: int,
        state: State | None,
        heard: str | None = None,
        reply: str | None = None,
    ) -> None:
        with self._lock:
            if press < self._press:
                return
            self._press = press
            self._active = state
            self._expires = None
            self._heard = heard
            self._reply = reply
            self._publish()

    def _set_problem(self, problem: Problem, present: bool) -> None:
        if present:
            self._problems.add(problem)
        else:
            self._problems.discard(problem)

    def _publish(self) -> None:
        idle = State.NOT_READY if self._problems else State.WAITING
        status = Status(
            self._active or idle, frozenset(self._problems), self._heard, self._reply
        )
        if status == self._published:
            return
        self._published = status
        try:
            self._on_change(status)
        except Exception:
            _log.exception("Showing the status failed")
