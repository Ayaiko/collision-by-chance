"""Pi gateway adapters (BMP280, KY-022, camera) with injected drivers and clocks.
No I2C, GPIO or camera hardware is touched."""
import unittest

from gateway.rover_v1.interfaces import Frame, IRCode
from gateway.rover_v1.pi_adapters import (Bmp280Adapter, CameraMonitor, FakeCamera,
                                          FakeEnvironmentSensor, FakeIRReceiver,
                                          IRMissionDecoder, KeymapError, ReplayCamera,
                                          load_keymap)


class Clock:
    def __init__(self, now=0): self.now = now
    def __call__(self): return self.now


class FakeBmpDriver:
    """Mimics a driver that reports pressure in Pa (like Adafruit/bmp280 libs)."""
    def __init__(self, temperature_c=25.0, pressure_pa=101325.0, error=None):
        self.temperature_c, self.pressure_pa, self.error = temperature_c, pressure_pa, error
    def read(self):
        if self.error: raise self.error
        return self.temperature_c, self.pressure_pa


class Bmp280Tests(unittest.TestCase):
    def test_converts_pa_to_hpa_once(self):
        a = Bmp280Adapter(FakeBmpDriver(25.0, 101325.0), Clock(7))
        s = a.read()
        self.assertTrue(s.valid)
        self.assertEqual(s.sampled_ms, 7)
        self.assertAlmostEqual(s.value.pressure_hpa, 1013.25)
        self.assertAlmostEqual(s.value.temperature_c, 25.0)

    def test_driver_error_is_invalid_not_zero(self):
        s = Bmp280Adapter(FakeBmpDriver(error=OSError("nack")), Clock()).read()
        self.assertFalse(s.valid)
        self.assertIsNone(s.value)
        self.assertEqual(s.reason, "disconnected")

    def test_out_of_range_values_are_invalid(self):
        for t, p in ((25.0, 29999.0), (25.0, 110001.0), (-41.0, 101325.0), (86.0, 101325.0),
                     (float("nan"), 101325.0), (25.0, float("inf"))):
            with self.subTest(t=t, p=p):
                s = Bmp280Adapter(FakeBmpDriver(t, p), Clock()).read()
                self.assertFalse(s.valid)
                self.assertIsNone(s.value)
                self.assertEqual(s.reason, "out_of_range")

    def test_event_payload_matches_v1_topic_fields(self):
        a = Bmp280Adapter(FakeBmpDriver(24.5, 100000.0), Clock())
        self.assertEqual(a.event(a.read()), {"temperature_c": 24.5, "pressure_hpa": 1000.0,
                                             "valid": True})
        bad = Bmp280Adapter(FakeBmpDriver(error=OSError()), Clock())
        self.assertEqual(bad.event(bad.read()), {"temperature_c": None, "pressure_hpa": None,
                                                 "valid": False})

    def test_fake_sensor_is_labelled_simulated(self):
        f = FakeEnvironmentSensor([(20.0, 1000.0)], Clock(3))
        self.assertTrue(f.simulated)
        s = f.read()
        self.assertTrue(s.valid)
        self.assertEqual(s.value.pressure_hpa, 1000.0)
        self.assertFalse(f.read().valid)  # script exhausted -> invalid, never repeats


KEYMAP = {"protocol": "NEC", "address": 0x00,
          "keys": {"0x45": "select_green_circle", "0x46": "select_red_triangle",
                   "0x47": "select_blue_square", "0x40": "start", "0x19": "stop", "0x15": "reset"}}


class IRTests(unittest.TestCase):
    def setUp(self):
        self.d = IRMissionDecoder(load_keymap(KEYMAP))

    def code(self, command, repeat=False, protocol="NEC", address=0):
        return IRCode(protocol=protocol, address=address, command=command, repeat=repeat)

    def test_known_keys(self):
        self.assertEqual(self.d.decode(self.code(0x45)),
                         {"event": "select", "target_class": "green_circle"})
        self.assertEqual(self.d.decode(self.code(0x47))["target_class"], "blue_square")
        self.assertEqual(self.d.decode(self.code(0x40)), {"event": "start", "target_class": None})
        self.assertEqual(self.d.decode(self.code(0x19))["event"], "stop")

    def test_unknown_key_protocol_or_address_is_ignored(self):
        self.assertEqual(self.d.decode(self.code(0x99))["event"], "unknown")
        self.assertEqual(self.d.decode(self.code(0x45, protocol="SONY"))["event"], "unknown")
        self.assertEqual(self.d.decode(self.code(0x45, address=7))["event"], "unknown")

    def test_repeat_frames_never_start_or_select(self):
        for cmd in (0x45, 0x40, 0x15):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.d.decode(self.code(cmd, repeat=True))["event"], "repeat")

    def test_repeat_of_stop_is_still_stop(self):
        self.assertEqual(self.d.decode(self.code(0x19, repeat=True))["event"], "stop")

    def test_event_payload_has_raw_code(self):
        p = self.d.event(self.code(0x45))
        self.assertEqual(p, {"protocol": "NEC", "address": 0, "command": 0x45, "repeat": False,
                             "event": "select", "target_class": "green_circle"})

    def test_keymap_must_be_explicit_and_complete(self):
        with self.assertRaises(KeymapError):
            load_keymap(None)  # never guess real key codes
        with self.assertRaises(KeymapError):
            load_keymap({**KEYMAP, "keys": {"0x45": "select_green_circle"}})  # no stop key
        with self.assertRaises(KeymapError):
            load_keymap({**KEYMAP, "keys": {**KEYMAP["keys"], "0x50": "fly"}})
        with self.assertRaises(KeymapError):
            load_keymap({**KEYMAP, "keys": {**KEYMAP["keys"], "0x50": "start"}})  # 2 start keys
        # Extra STOP keys are allowed: more ways to stop is safer.
        load_keymap({**KEYMAP, "keys": {**KEYMAP["keys"], "0x50": "stop"}})

    def test_fake_receiver(self):
        r = FakeIRReceiver([self.code(0x45)])
        self.assertTrue(r.simulated)
        self.assertEqual(r.poll().command, 0x45)
        self.assertIsNone(r.poll())


def frame(i, t, w=4, h=2):
    return Frame(frame_id=i, captured_ms=t, width=w, height=h, rgb888=bytes(w * h * 3))


class CameraTests(unittest.TestCase):
    def test_replay_camera_yields_frames_then_fails(self):
        c = ReplayCamera([frame(1, 10), frame(2, 20)])
        self.assertTrue(c.simulated)
        self.assertEqual(c.capture().frame_id, 1)
        self.assertEqual(c.capture().frame_id, 2)
        with self.assertRaises(IOError):
            c.capture()

    def test_fake_camera_stamps_with_injected_clock(self):
        clk = Clock(100)
        c = FakeCamera(width=4, height=2, clock=clk)
        f1 = c.capture(); clk.now = 133; f2 = c.capture()
        self.assertEqual((f1.frame_id, f1.captured_ms, f2.frame_id, f2.captured_ms), (1, 100, 2, 133))
        self.assertEqual(len(f1.rgb888), 4 * 2 * 3)

    def test_frame_size_must_match_dimensions(self):
        with self.assertRaises(ValueError):
            ReplayCamera([Frame(1, 0, 4, 2, b"\x00" * 5)]).capture()

    def test_monitor_flags_stale_missing_and_non_monotonic(self):
        clk = Clock(0)
        m = CameraMonitor(max_age_ms=200, clock=clk)
        self.assertEqual(m.health(), "no_frame")
        m.accept(frame(1, 0)); clk.now = 199
        self.assertEqual(m.health(), "ok")
        clk.now = 200
        self.assertEqual(m.health(), "stale")
        clk.now = 210
        self.assertFalse(m.accept(frame(1, 205)))  # repeated frame id rejected
        self.assertEqual(m.health(), "stale")
        self.assertTrue(m.accept(frame(2, 150)))
        self.assertEqual(m.health(), "ok")          # age 60 ms
        self.assertFalse(m.accept(frame(3, 140)))  # captured before last accepted frame
        clk.now = 350
        self.assertEqual(m.health(), "stale")

    def test_monitor_records_capture_failure(self):
        clk = Clock(0)
        m = CameraMonitor(max_age_ms=200, clock=clk)
        m.accept(frame(1, 0))
        m.failed("camera_error")
        self.assertEqual(m.health(), "camera_error")


if __name__ == "__main__":
    unittest.main()
