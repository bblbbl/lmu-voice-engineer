import unittest

from voice_engineer.status import (
    GAME_LOST_SECONDS,
    RESULT_SECONDS,
    Problem,
    State,
    StatusTracker,
)


class StatusTrackerTest(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.statuses = []
        self.tracker = StatusTracker(self.statuses.append, lambda: self.now)
        self.tracker.start()

    def assert_state(self, state):
        self.assertEqual(self.statuses[-1].state, state)

    def test_not_ready_until_the_game_is_seen(self):
        self.assert_state(State.NOT_READY)
        self.assertEqual(self.statuses[-1].problems, {Problem.GAME})
        self.tracker.game(False)
        self.assert_state(State.NOT_READY)
        self.tracker.game(True)
        self.assert_state(State.WAITING)

    def test_short_loss_of_telemetry_is_ignored(self):
        self.tracker.game(True)
        self.now += GAME_LOST_SECONDS / 2
        self.tracker.game(False)
        self.assert_state(State.WAITING)
        self.now += GAME_LOST_SECONDS / 2
        self.tracker.game(False)
        self.assert_state(State.NOT_READY)

    def test_every_problem_has_to_be_solved(self):
        self.tracker.microphone(False)
        self.tracker.game(True)
        self.assert_state(State.NOT_READY)
        self.assertEqual(self.statuses[-1].problems, {Problem.MICROPHONE})
        self.tracker.microphone(True)
        self.assert_state(State.WAITING)

    def test_outcome_disappears_some_time_after_the_reply(self):
        self.tracker.game(True)
        self.tracker.processing(1)
        self.tracker.finished(1, True, "heard", "reply")
        self.now += 60  # A long reply.
        self.tracker.tick()
        self.assert_state(State.SUCCESS)
        self.tracker.replied(1)
        self.tracker.tick()
        self.assert_state(State.SUCCESS)
        self.now += RESULT_SECONDS
        self.tracker.tick()
        self.assert_state(State.WAITING)
        self.assertEqual(self.statuses[-1].reply, "reply")

    def test_newer_press_wins(self):
        self.tracker.processing(1)
        self.tracker.listening(2)
        self.tracker.finished(1, True, "old", "old")
        self.tracker.replied(1)
        self.now += RESULT_SECONDS
        self.tracker.tick()
        self.assert_state(State.LISTENING)
        self.assertIsNone(self.statuses[-1].heard)

    def test_accidental_press(self):
        self.tracker.game(True)
        self.tracker.listening(1)
        self.tracker.processing(1)
        self.tracker.ignored(1)
        self.assert_state(State.WAITING)

    def test_reports_only_changes(self):
        for _ in range(3):
            self.tracker.game(True)
            self.tracker.tick()
        self.assertEqual(len(self.statuses), 2)

    def test_survives_a_failing_listener(self):
        def fail(status):
            raise RuntimeError("broken")

        tracker = StatusTracker(fail)
        with self.assertLogs("voice_engineer.status"):
            tracker.start()


if __name__ == "__main__":
    unittest.main()
