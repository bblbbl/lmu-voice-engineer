import ctypes
import mmap
import sys
import unittest

from voice_engineer.commands import Compound, Wheel
from voice_engineer.game.client import GameResponseError
from voice_engineer.game.lmu_shared_memory import lmu_data
from voice_engineer.game.telemetry import Leader, TelemetryReader


def game_memory():
    """Filled in by hand, not recorded from a running game."""
    data = lmu_data.LMUObjectOut()
    info = data.scoring.scoringInfo
    info.mSession = 10
    info.mTrackName = b"Indianapolis"
    info.mNumVehicles = 3
    info.mCurrentET = 600.0
    info.mEndET = 3600.0
    info.mMaxLaps = 2**31 - 1
    info.mLapDist = 4000.0
    for index, vehicle in enumerate(data.scoring.vehScoringInfo[:3]):
        vehicle.mID = 10 + index
        vehicle.mPlace = 3 - index
        vehicle.mLapDist = 1000.0 * (index + 1)
        vehicle.mBestLapTime = 80.0 + index
    data.scoring.vehScoringInfo[1].mIsPlayer = True
    data.telemetry.playerHasVehicle = True
    data.telemetry.playerVehicleIdx = 2  # The two lists may differ in order.
    car = data.telemetry.telemInfo[2]
    car.mID = 11
    car.mVehicleName = b"Car"
    car.mElapsedTime = 600.05
    car.mLapNumber = 7
    car.mLapStartET = 580.0
    car.mFuel = 55.5
    car.mFuelCapacity = 110.0
    car.mVirtualEnergy = 0.5
    for wheel, compound in zip(car.mWheels, (1, 1, 1, 3), strict=True):
        wheel.mCompoundType = compound
    return data


class TelemetryReaderTest(unittest.TestCase):
    def setUp(self):
        self.data = game_memory()

    def read(self):
        return TelemetryReader(lambda: bytes(self.data)).read()

    def test_struct_sizes_match_the_game_header(self):
        # The sizes come from the tests of pyLMUSharedMemory.
        for struct, size in (
            (lmu_data.LMUVehicleTelemetry, 1888),
            (lmu_data.LMUVehicleScoring, 584),
            (lmu_data.LMUScoringInfo, 548),
            (lmu_data.LMUObjectOut, 324820),
        ):
            self.assertEqual(ctypes.sizeof(struct), size)

    def test_timed_race(self):
        state = self.read()
        self.assertEqual(state.session, (10, "Indianapolis", "Car"))
        self.assertTrue(state.is_race)
        self.assertEqual((state.completed_laps, state.lap_start), (7, 580.0))
        self.assertEqual((state.fuel, state.tank, state.energy), (55.5, 110.0, 50.0))
        self.assertEqual((state.time_left, state.total_laps), (3000.0, None))
        self.assertEqual(state.lap_progress, 0.5)
        self.assertEqual(state.leader, Leader(0.75, 82.0))

    def test_fitted_tyres(self):
        tyres = self.read().tyres
        self.assertEqual(tyres[Wheel.FRONT_LEFT], Compound.MEDIUM)
        self.assertEqual(tyres[Wheel.REAR_RIGHT], Compound.WET)

    def test_unknown_tyres(self):
        self.data.telemetry.telemInfo[2].mWheels[0].mCompoundType = 9
        with self.assertRaises(GameResponseError):
            self.read()

    def test_race_with_fixed_laps(self):
        self.data.scoring.scoringInfo.mMaxLaps = 30
        self.data.scoring.scoringInfo.mEndET = 0
        state = self.read()
        self.assertEqual((state.time_left, state.total_laps), (None, 30))

    def test_leader_without_a_lap_time(self):
        self.data.scoring.vehScoringInfo[2].mBestLapTime = -1
        self.assertIsNone(self.read().leader.best_lap_time)

    def test_not_in_a_car(self):
        self.data.telemetry.playerHasVehicle = False
        self.assertIsNone(self.read())

    def test_empty_memory(self):
        self.data = lmu_data.LMUObjectOut()
        self.assertIsNone(self.read())

    def test_game_closed(self):
        self.assertIsNone(TelemetryReader(lambda: None).read())

    def test_ignores_torn_reads(self):
        torn = game_memory()
        torn.telemetry.telemInfo[2].mFuel = 1e300
        reads = [bytes(torn), bytes(self.data), bytes(self.data)]
        self.assertEqual(TelemetryReader(lambda: reads.pop(0)).read().fuel, 55.5)

    def test_never_stable(self):
        def read():
            self.data.telemetry.telemInfo[2].mFuel -= 1
            return bytes(self.data)

        with self.assertRaises(GameResponseError):
            TelemetryReader(read).read()

    def test_unreadable(self):
        def fail():
            raise OSError("denied")

        with self.assertRaises(GameResponseError):
            TelemetryReader(fail).read()
        self.data.telemetry.telemInfo[2].mFuel = float("nan")
        with self.assertRaises(GameResponseError):
            self.read()

    @unittest.skipUnless(sys.platform == "win32", "needs Windows")
    def test_windows_shared_memory(self):
        from voice_engineer.game.shared_memory import read_shared_memory

        name = "voice_engineer_test"
        self.assertIsNone(read_shared_memory(name, 4))
        with mmap.mmap(-1, 4, name) as memory:
            memory[:] = b"data"
            self.assertEqual(read_shared_memory(name, 4), b"data")
        self.assertIsNone(read_shared_memory(name, 4))


if __name__ == "__main__":
    unittest.main()
