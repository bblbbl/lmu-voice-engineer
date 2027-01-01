import unittest
from unittest.mock import PropertyMock, patch

import sounddevice as sd

from voice_engineer.speech import devices
from voice_engineer.speech.audio import Audio, AudioDeviceError
from voice_engineer.speech.devices import AudioDevice, audio_devices, device_index
from voice_engineer.speech.player import Player
from voice_engineer.speech.recorder import Recorder

MME, WASAPI = 0, 1
CUT = "Headset Microphone (HyperX Clou"
FULL = "Headset Microphone (HyperX Cloud II)"


def device(name, hostapi, inputs, outputs):
    return {
        "name": name,
        "hostapi": hostapi,
        "max_input_channels": inputs,
        "max_output_channels": outputs,
    }


# What Windows shows, according to the source code of PortAudio.
WINDOWS = [
    device("Переназначение звуковых устр. - Input", MME, 2, 0),
    device(CUT, MME, 1, 0),
    device("Микрофон (USB)", MME, 1, 0),
    device("Микрофон (USB)", MME, 1, 0),
    device("Microsoft Sound Mapper - Output", MME, 0, 2),
    device("Динамики (USB)", MME, 0, 2),
    device(FULL, WASAPI, 1, 0),
    device("Динамики (USB)", WASAPI, 0, 2),
]


class DevicesTest(unittest.TestCase):
    def setUp(self):
        listed = [{**item, "index": index} for index, item in enumerate(WINDOWS)]
        self.query = self.start(
            patch.object(sd, "query_devices", side_effect=lambda: listed)
        )
        self.start(
            patch.object(
                type(sd.default), "hostapi", PropertyMock(return_value=MME), create=True
            )
        )

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_each_device_is_listed_once(self):
        found = audio_devices()
        self.assertEqual(
            found.microphones,
            (
                AudioDevice(CUT, FULL),
                AudioDevice("Микрофон (USB)", "Микрофон (USB)"),
            ),
        )
        self.assertEqual(
            found.speakers, (AudioDevice("Динамики (USB)", "Динамики (USB)"),)
        )

    def test_index(self):
        self.assertIsNone(device_index(None, "input"))
        self.assertEqual(device_index(CUT, "input"), 1)
        self.assertEqual(device_index("Микрофон (USB)", "input"), 2)
        self.assertEqual(device_index("Динамики (USB)", "output"), 5)
        for name, kind in (("Динамики (USB)", "input"), ("gone", "output")):
            with self.assertRaises(AudioDeviceError):
                device_index(name, kind)

    def test_portaudio_does_not_work(self):
        self.query.side_effect = sd.PortAudioError("broken")
        with self.assertLogs("voice_engineer.speech.devices"):
            self.assertEqual(audio_devices(), devices.AudioDevices())
        with self.assertRaises(AudioDeviceError):
            device_index(CUT, "input")

    def test_recorder_uses_the_chosen_device(self):
        with patch.object(sd, "RawInputStream") as stream:
            recorder = Recorder("gone")
            with self.assertRaises(AudioDeviceError):  # Never another microphone.
                recorder.prepare()
            stream.assert_not_called()
            recorder.set_device(CUT)
            recorder.prepare()
            self.assertEqual(stream.call_args.kwargs["device"], 1)
            recorder.set_device(None)
            stream.return_value.close.assert_called_once_with()
            recorder.prepare()
            self.assertIsNone(stream.call_args.kwargs["device"])

    def test_player_uses_the_chosen_device_or_the_default_one(self):
        with patch.object(sd, "RawOutputStream") as stream:
            stream.return_value.__exit__.return_value = False
            player = Player("Динамики (USB)")
            player.play(Audio(b"", 22_050), lambda: False)
            self.assertEqual(stream.call_args.kwargs["device"], 5)
            player.set_device("gone")
            with self.assertLogs("voice_engineer.speech.player"):
                player.play(Audio(b"", 22_050), lambda: False)
            self.assertIsNone(stream.call_args.kwargs["device"])


class RefreshTest(unittest.TestCase):
    def test_portaudio_still_works(self):
        devices.refresh()
        self.assertEqual(sd._initialized, 1)
        sd.query_devices()

    def test_recovers_after_a_failure(self):
        self.addCleanup(devices.refresh)
        with (
            patch.object(sd, "_initialize", side_effect=sd.PortAudioError("broken")),
            self.assertRaises(AudioDeviceError),
        ):
            devices.refresh()
        devices.refresh()
        sd.query_devices()


if __name__ == "__main__":
    unittest.main()
