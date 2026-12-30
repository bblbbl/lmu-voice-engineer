import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import sounddevice as sd

from voice_engineer.speech.audio import Audio, AudioDeviceError, ModelError, SpeechError
from voice_engineer.speech.player import Player
from voice_engineer.speech.recognizer import Recognizer
from voice_engineer.speech.recorder import SAMPLE_RATE, Recorder
from voice_engineer.speech.synthesizer import Synthesizer


class RecorderTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(sd, "RawInputStream")
        self.open_stream = patcher.start()
        self.stream = self.open_stream.return_value
        self.addCleanup(patcher.stop)

    def feed(self, data):
        callback = self.open_stream.call_args.kwargs["callback"]
        callback(memoryview(data), len(data) // 2, None, None)

    def test_returns_what_was_captured(self):
        recorder = Recorder()
        recorder.start()
        self.feed(b"\x01\x02")
        self.feed(b"\x03\x04")
        self.assertEqual(recorder.stop(), Audio(b"\x01\x02\x03\x04", SAMPLE_RATE))

    def test_recordings_are_independent(self):
        recorder = Recorder()
        recorder.start()
        self.feed(b"\x01\x02")
        first = recorder.stop()
        recorder.start()
        self.feed(b"\x03\x04")
        self.assertEqual(recorder.stop().pcm, b"\x03\x04")
        self.assertEqual(first.pcm, b"\x01\x02")
        self.open_stream.assert_called_once()

    def test_prepare_does_not_capture(self):
        Recorder().prepare()
        self.open_stream.assert_called_once()
        self.stream.start.assert_not_called()

    def test_repeated_start_keeps_recording(self):
        recorder = Recorder()
        recorder.start()
        self.feed(b"\x01\x02")
        recorder.start()
        self.assertEqual(recorder.stop().pcm, b"\x01\x02")

    def test_stop_without_start(self):
        self.assertEqual(Recorder().stop().pcm, b"")

    def test_time_limit(self):
        recorder = Recorder(max_seconds=2 / SAMPLE_RATE)
        recorder.start()
        with self.assertRaises(sd.CallbackStop):
            self.feed(b"\x01\x02\x03\x04\x05\x06")
        self.assertEqual(recorder.stop().pcm, b"\x01\x02\x03\x04")

    def test_no_microphone(self):
        for error in (sd.PortAudioError("none"), ValueError("no match")):
            with self.subTest(error=error):
                self.open_stream.side_effect = error
                with self.assertRaises(AudioDeviceError):
                    Recorder().start()

    def test_recovers_after_device_failure(self):
        for method in ("start", "stop"):
            with self.subTest(method=method):
                self.open_stream.reset_mock()
                recorder = Recorder()
                getattr(self.stream, method).side_effect = sd.PortAudioError("gone")
                with self.assertRaises(AudioDeviceError):
                    recorder.start()
                    recorder.stop()
                getattr(self.stream, method).side_effect = None
                recorder.start()
                self.feed(b"\x01\x02")
                self.assertEqual(recorder.stop().pcm, b"\x01\x02")
                self.assertEqual(self.open_stream.call_count, 2)


class RecognizerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        for name in ("Model", "KaldiRecognizer", "SetLogLevel"):
            patcher = patch(f"vosk.{name}")
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.Model.return_value.vosk_model_find_word.return_value = 1

    def recognize(self, *words):
        result = {"text": " ".join(w for w, _ in words)}
        if words:
            result["result"] = [{"word": w, "conf": c} for w, c in words]
        self.KaldiRecognizer.return_value.FinalResult.return_value = json.dumps(result)
        return Recognizer(self.folder).recognize(Audio(b"\0\0", SAMPLE_RATE))

    def test_text_and_lowest_confidence(self):
        result = self.recognize(("восемьдесят", 0.9), ("литров", 0.6))
        self.assertEqual(result.text, "восемьдесят литров")
        self.assertEqual(result.confidence, 0.6)

    def test_nothing_heard(self):
        result = self.recognize()
        self.assertEqual((result.text, result.confidence), ("", 0.0))

    def test_unknown_word_means_no_confidence(self):
        result = self.recognize(("fuel", 1.0), ("[unk]", 1.0))
        self.assertEqual(result.confidence, 0.0)

    def test_vocabulary_is_split_into_words(self):
        Recognizer(self.folder, ["add fuel", "fuel ratio"])
        grammar = json.loads(self.KaldiRecognizer.call_args.args[2])
        self.assertEqual(grammar, ["add", "fuel", "ratio", "[unk]"])

    def test_warns_about_words_missing_from_model(self):
        self.Model.return_value.vosk_model_find_word.side_effect = (
            lambda word: -1 if word == "софт" else 1
        )
        with self.assertLogs("voice_engineer.speech.recognizer") as logs:
            Recognizer(self.folder, ["софт", "шины"])
        self.assertIn("софт", logs.output[0])
        self.assertNotIn("шины", logs.output[0])

    def test_model_errors(self):
        with self.assertRaises(ModelError):
            Recognizer(self.folder + "/missing")
        self.Model.side_effect = Exception("Failed to create a model")
        with self.assertRaises(ModelError):
            Recognizer(self.folder)

    def test_wrong_sample_rate(self):
        with self.assertRaises(ValueError):
            Recognizer(self.folder).recognize(Audio(b"", 8000))


class PlayerTest(unittest.TestCase):
    AUDIO = Audio(bytes(range(200)) * 100, 22_050)

    def setUp(self):
        patcher = patch.object(sd, "RawOutputStream")
        self.open_stream = patcher.start()
        self.stream = self.open_stream.return_value.__enter__.return_value
        self.open_stream.return_value.__exit__.return_value = False
        self.addCleanup(patcher.stop)

    def written(self):
        return b"".join(c.args[0] for c in self.stream.write.call_args_list)

    def test_plays_everything(self):
        Player().play(self.AUDIO)
        self.assertEqual(self.written(), self.AUDIO.pcm)
        self.assertEqual(self.open_stream.call_args.kwargs["samplerate"], 22_050)
        self.stream.stop.assert_called_once()

    def test_stop_interrupts_and_next_play_works(self):
        player = Player()
        self.stream.write.side_effect = lambda data: player.stop()
        player.play(self.AUDIO)
        self.stream.write.assert_called_once()
        self.stream.abort.assert_called_once()

        self.stream.write.side_effect = None
        self.stream.write.reset_mock()
        player.play(self.AUDIO)
        self.assertEqual(self.written(), self.AUDIO.pcm)

    def test_no_output_device(self):
        self.open_stream.side_effect = sd.PortAudioError("none")
        with self.assertRaises(AudioDeviceError):
            Player().play(self.AUDIO)


class SynthesizerTest(unittest.TestCase):
    MODULE = "voice_engineer.speech.synthesizer"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "voice.onnx"
        Path(f"{self.path}.json").write_text("{}")
        for name in ("PiperConfig", "PiperVoice", "onnxruntime.InferenceSession"):
            patcher = patch(f"{self.MODULE}.{name}")
            setattr(self, name.split(".")[-1], patcher.start())
            self.addCleanup(patcher.stop)
        self.voice = self.PiperVoice.return_value
        self.voice.config.sample_rate = 10

    def test_joins_sentences_with_a_pause(self):
        self.voice.synthesize.return_value = [
            SimpleNamespace(audio_int16_bytes=b"\x01\x02"),
            SimpleNamespace(audio_int16_bytes=b"\x03\x04"),
        ]
        audio = Synthesizer(self.path).synthesize("One. Two.")
        self.assertEqual(audio, Audio(b"\x01\x02\0\0\0\0\x03\x04", 10))

    def test_nothing_to_say(self):
        self.voice.synthesize.return_value = []
        self.assertEqual(Synthesizer(self.path).synthesize("").pcm, b"")

    def test_synthesis_failure(self):
        self.voice.synthesize.side_effect = RuntimeError("broken")
        with self.assertRaises(SpeechError):
            Synthesizer(self.path).synthesize("One")

    def test_voice_cannot_be_loaded(self):
        with self.assertRaises(ModelError):
            Synthesizer(self.path.with_name("missing.onnx"))
        self.InferenceSession.side_effect = RuntimeError("corrupt")
        with self.assertRaises(ModelError):
            Synthesizer(self.path)


if __name__ == "__main__":
    unittest.main()
