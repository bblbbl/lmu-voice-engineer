import queue
import threading
import time
import unittest
from unittest.mock import patch

from voice_engineer.app import App
from voice_engineer.commands import SetVirtualEnergy
from voice_engineer.engineer.results import Failed, Failure, RefuelSet
from voice_engineer.intents.parser import Parser
from voice_engineer.locales import load_locale
from voice_engineer.responses import Responder
from voice_engineer.speech.audio import Audio, AudioDeviceError
from voice_engineer.speech.recognizer import Recognition, Word
from voice_engineer.status import Problem, State

SECOND = bytes(32_000)
CONFIRMATION = "Energy 80 percent, ratio 0.76, 61 litres."


class Fakes:
    """Stands in for every slow or physical part of the app."""

    def __init__(self):
        self.said = "energy eighty percent"
        self.pcm = SECOND
        self.log = queue.Queue()
        self.start_error = None
        self.prepare_error = None
        self.polled = threading.Event()
        self.executing = threading.Event()
        self.may_finish = threading.Event()
        self.may_finish.set()
        self.play_until_interrupted = False
        self.closed = False
        self.poll_error = None
        self.failure = None
        self.play_error = None

    # Recorder
    def set_device(self, device):
        self.log.put(("device", device))

    def prepare(self):
        if self.prepare_error:
            raise self.prepare_error

    def refresh_devices(self):
        self.log.put("refresh")

    def start(self):
        if self.start_error:
            raise self.start_error
        self.log.put("recording")

    def stop(self):
        return Audio(self.pcm, 16_000)

    def close(self):
        self.closed = True

    # Recognizer
    def recognize(self, audio):
        if isinstance(self.said, Exception):
            raise self.said
        return Recognition(tuple(Word(word, 1.0) for word in self.said.split()))

    # Engineer
    def poll(self):
        self.polled.set()
        if self.poll_error:
            raise self.poll_error
        return True

    def execute(self, command):
        self.executing.set()
        self.may_finish.wait(2)
        self.log.put(command)
        if self.failure:
            return Failed(self.failure)
        return RefuelSet(command.percent, 0.76, command.percent * 0.76)

    # Synthesizer and player
    def synthesize(self, text):
        return text

    def play(self, audio, interrupted):
        self.log.put(audio)
        if self.play_error:
            raise self.play_error
        if self.play_until_interrupted:
            while not interrupted():
                threading.Event().wait(0.005)
            self.log.put("silenced")


class AppTest(unittest.TestCase):
    def setUp(self):
        locale = load_locale("en")
        self.fakes = Fakes()
        self.statuses = []
        self.app = App(
            self.fakes,
            self.fakes,
            Parser(locale),
            self.fakes,
            Responder(locale),
            Responder(locale, written=True),
            self.fakes,
            self.fakes,
            self.statuses.append,
            self.fakes.refresh_devices,
        )
        self.running = False

    def start(self):
        self.app.start()
        self.running = True
        self.addCleanup(self.stop)

    def stop(self):
        if self.running:
            self.running = False
            self.app.stop()

    def talk(self):
        self.app.on_press()
        self.app.on_release()

    def expect(self, *events):
        for event in events:
            self.assertEqual(self.fakes.log.get(timeout=2), event)

    def expect_silence(self):
        self.stop()
        self.assertTrue(self.fakes.log.empty())

    def test_command_is_executed_and_confirmed(self):
        self.start()
        for _ in range(2):
            self.talk()
            self.expect("recording", SetVirtualEnergy(80), CONFIRMATION)

    def test_not_understood(self):
        self.fakes.said = "energy [unk] percent"
        self.start()
        self.talk()
        self.expect("recording", "Say again?")

    def test_accidental_press_is_ignored(self):
        self.fakes.pcm = bytes(3_200)
        self.start()
        self.talk()
        self.expect("recording")
        self.expect_silence()

    def test_microphone_failure_is_reported_once_and_recovers(self):
        self.fakes.start_error = AudioDeviceError("unplugged")
        self.start()
        with self.assertLogs("voice_engineer.app"):
            self.talk()
            self.expect("The microphone is not working.")
        self.fakes.start_error = None
        self.talk()
        # It may have been connected again.
        self.expect("refresh", "recording", SetVirtualEnergy(80), CONFIRMATION)

    def test_change_audio_devices(self):
        self.fakes.play_until_interrupted = True
        self.start()
        self.talk()
        self.expect("recording", SetVirtualEnergy(80), CONFIRMATION)
        change = threading.Thread(target=self.app.set_audio, args=("Mic", "Headset"))
        change.start()
        self.expect(("device", "Mic"))
        time.sleep(0.05)
        self.assertTrue(change.is_alive())  # A reply is being spoken.
        self.assertTrue(self.fakes.log.empty())
        self.app._last_press += 1  # Silences it.
        self.expect("silenced", ("device", "Headset"), "refresh")
        change.join(2)
        self.assertFalse(change.is_alive())
        self.assertNotIn(Problem.MICROPHONE, self.statuses[-1].problems)

    def test_chosen_microphone_does_not_work(self):
        self.start()
        self.fakes.prepare_error = AudioDeviceError("not connected")
        with self.assertLogs("voice_engineer.app"):
            self.app.set_audio("Mic", None)
        self.assertIn(Problem.MICROPHONE, self.statuses[-1].problems)
        self.expect(("device", "Mic"), ("device", None), "refresh")
        self.talk()  # By now it has been connected.
        self.expect("refresh", "recording", SetVirtualEnergy(80), CONFIRMATION)
        self.stop()
        self.assertNotIn(Problem.MICROPHONE, self.statuses[-1].problems)

    def test_survives_unexpected_errors(self):
        self.fakes.poll_error = RuntimeError("must not stop the app")
        self.fakes.said = RuntimeError("broken")
        self.start()
        with self.assertLogs("voice_engineer.app"):
            self.talk()
            self.expect("recording")
            self.assertTrue(self.fakes.polled.wait(2))
        self.fakes.said = "energy eighty percent"
        self.talk()
        self.expect("recording", SetVirtualEnergy(80), CONFIRMATION)

    def test_press_silences_the_reply(self):
        self.fakes.play_until_interrupted = True
        self.start()
        self.talk()
        self.expect("recording", SetVirtualEnergy(80), CONFIRMATION)
        self.app.on_press()
        events = {self.fakes.log.get(timeout=2) for _ in range(2)}
        self.assertEqual(events, {"recording", "silenced"})
        self.app.on_release()

    def test_records_while_a_command_is_executed(self):
        self.fakes.may_finish.clear()
        self.start()
        self.talk()
        self.expect("recording")
        self.assertTrue(self.fakes.executing.wait(2))
        self.app.on_press()
        self.expect("recording")
        self.fakes.may_finish.set()
        # The first command is carried out, but its reply would talk over us.
        self.expect(SetVirtualEnergy(80))
        self.app.on_release()
        self.expect(SetVirtualEnergy(80), CONFIRMATION)

    def wait_for(self, state):
        """Returns the status with that state."""
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            for status in list(self.statuses):
                if status.state is state:
                    return status
            time.sleep(0.005)
        self.fail(f"No {state} in {self.statuses}")

    def states(self):
        return [status.state for status in self.statuses]

    def test_status_of_a_successful_command(self):
        self.start()
        self.wait_for(State.WAITING)
        self.talk()
        status = self.wait_for(State.SUCCESS)
        self.assertEqual(status.heard, "energy eighty percent")
        self.assertEqual(status.reply, CONFIRMATION)
        self.assertEqual(
            self.states(),
            [
                State.NOT_READY,
                State.WAITING,
                State.LISTENING,
                State.PROCESSING,
                State.SUCCESS,
            ],
        )

    def test_status_of_failures(self):
        cases = {
            "not understood": {"said": "energy [unk] percent"},
            "not carried out": {"failure": Failure.NOT_AVAILABLE},
            "unexpected error": {"said": RuntimeError("broken")},
        }
        self.start()
        for name, changes in cases.items():
            with self.subTest(name), patch.multiple(self.fakes, **changes):
                self.statuses.clear()
                self.talk()
                self.wait_for(State.FAILURE)
                self.assertNotIn(State.SUCCESS, self.states())

    def test_status_is_success_even_if_the_reply_cannot_be_played(self):
        self.fakes.play_error = AudioDeviceError("unplugged")
        self.start()
        self.talk()
        self.wait_for(State.SUCCESS)
        self.expect("recording", SetVirtualEnergy(80), CONFIRMATION)
        self.stop()
        self.assertNotIn(State.FAILURE, self.states())

    def test_status_shows_a_broken_microphone(self):
        self.fakes.start_error = AudioDeviceError("unplugged")
        self.start()
        self.talk()
        status = self.wait_for(State.FAILURE)
        self.assertIn(Problem.MICROPHONE, status.problems)
        self.assertNotIn(State.LISTENING, self.states())

    def test_stop(self):
        self.fakes.play_until_interrupted = True
        self.start()
        self.talk()
        self.expect("recording", SetVirtualEnergy(80), CONFIRMATION)
        self.stop()
        self.expect("silenced")
        self.assertTrue(self.fakes.closed)


if __name__ == "__main__":
    unittest.main()
