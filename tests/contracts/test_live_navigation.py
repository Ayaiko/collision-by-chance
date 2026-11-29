"""Physical-input navigation preview, exercised with controlled I/O and clocks."""

import io
import json
import runpy
from pathlib import Path
from types import SimpleNamespace
import time
import unittest
from unittest.mock import Mock, patch

from gateway.rover_v1.interfaces import Detection, Frame
from gateway.rover_v1.serial_bridge import BridgeError, FakeTransport, PySerialTransport
from gateway.rover_v1.serial_contract import encode
from tests.contracts.test_serial_bridge import Clock, hello, status, telemetry

ROOT = Path(__file__).resolve().parents[2]


class SensorInput(FakeTransport):
    simulated = False


class Camera:
    simulated = False

    def __init__(self, clock):
        self.clock = clock
        self.frame_id = 0

    def capture(self):
        self.frame_id += 1
        return Frame(self.frame_id, self.clock(), 1, 1, b"\xff\xff\xff")


class LiveNavigationTests(unittest.TestCase):
    def setUp(self):
        self.transport = SensorInput()
        self.camera = Camera(Clock())
        self.clock = self.camera.clock

    def observer(self, detector=lambda frame: ()):
        from gateway.rover_v1.live_navigation import LiveNavigationObserver
        return LiveNavigationObserver(self.transport, clock_ms=self.clock, target="red_triangle",
                                      camera=self.camera, detector=detector)

    def feed(self, seq, *, boot="boot-a1", distance=800, simulated=False, old=False):
        message = telemetry(seq=seq, up=1000 + seq * 100, boot=boot)
        message["simulated"] = simulated
        message["samples"]["distance"]["value"] = distance
        if old:
            message["samples"]["distance"]["sample_ms"] -= 450
        self.transport.incoming(encode(message))

    def start(self, observer):
        self.assertEqual(observer.step()["decision"]["state"], "IDLE")
        self.feed(2)
        self.assertEqual(observer.step()["decision"]["state"], "ARMING")
        self.clock.now = 300
        self.feed(3)
        self.assertEqual(observer.step()["decision"]["intent"]["action"], "FORWARD")

    def test_pi_clock_and_node_clock_logged_separately_and_obstacle_yields_stop(self):
        observer = self.observer()
        self.start(observer)
        self.clock.now = 400
        self.feed(4, distance=380)
        record = observer.step()
        self.assertEqual(record["serial"]["frames"][0]["samples"]["distance"]["value"], 380)
        self.assertEqual(record["serial"]["frames"][0]["uptime_ms"], 1400)
        self.assertEqual(record["pi_ms"], 400)
        self.assertEqual(record["camera"]["captured_ms"], 400)
        self.assertEqual(record["decision"]["intent"]["action"], "STOP")
        self.clock.now = 600
        self.feed(5, distance=360)
        decision = observer.step()["decision"]
        self.assertEqual((decision["state"], decision["reason"]),
                         ("INCOMPLETE", "forward_blocked_turning_not_commissioned"))
        self.assertEqual(self.transport.written, [])

    def test_three_separate_live_camera_frames_can_confirm_target(self):
        def detector(frame):
            if frame.frame_id >= 4:
                return (Detection(frame.frame_id, "red_triangle", 0.9, (0, 0, 1, 1), 1.0, True),)
            return ()

        observer = self.observer(detector)
        self.start(observer)
        for seq in range(4, 7):
            self.clock.now += 100
            self.feed(seq)
            record = observer.step()
            self.assertEqual(record["decision"]["intent"]["action"], "STOP")
        self.assertEqual(record["decision"]["state"], "MISSION_COMPLETE")
        self.assertEqual(self.transport.written, [])

    def test_serial_age_and_old_node_sensor_sample_both_stop_proposed_motion(self):
        observer = self.observer()
        self.start(observer)
        self.clock.now = 400
        self.feed(4, old=True)
        record = observer.step()
        self.assertEqual(record["serial"]["stale_samples"], ["distance"])
        self.assertEqual(record["decision"]["intent"]["action"], "STOP")
        self.clock.now = 800
        record = observer.step()
        self.assertEqual(record["decision"]["state"], "FAULT")
        self.assertFalse(record["serial"]["fresh"])
        self.assertEqual(self.transport.written, [])

    def test_a_slow_detector_cannot_make_buffered_telemetry_appear_fresh(self):
        def detector(frame):
            if frame.frame_id >= 4:
                self.clock.now += 350
            return ()

        observer = self.observer(detector)
        self.start(observer)
        self.clock.now = 400
        self.feed(4)
        record = observer.step()
        self.assertEqual(record["serial"]["age_ms"], 350)
        self.assertEqual(record["decision"]["state"], "FAULT")
        self.assertEqual(record["decision"]["intent"]["action"], "STOP")

    def test_freshness_budget_combines_pending_time_with_inference_time(self):
        def detector(frame):
            if frame.frame_id >= 4:
                self.clock.now += 200
            return ()

        observer = self.observer(detector)
        self.start(observer)
        self.clock.now = 500
        self.feed(4)
        record = observer.step()
        self.assertEqual(record["serial"]["age_ms"], 200)
        self.assertFalse(record["serial"]["fresh"])
        self.assertEqual(record["decision"]["intent"]["action"], "STOP")

    def test_long_poll_gap_rejects_buffered_frames_even_before_mission_starts(self):
        observer = self.observer()
        self.assertEqual(observer.step()["decision"]["state"], "IDLE")
        self.feed(2)
        self.clock.now = 900
        record = observer.step()
        self.assertEqual(record["fault"], "serial_poll_gap")
        self.assertFalse(record["serial"]["fresh"])
        self.assertEqual(record["decision"]["intent"]["action"], "STOP")

    def test_bad_serial_input_does_not_reuse_the_last_clear_sample(self):
        observer = self.observer()
        self.start(observer)
        self.transport.incoming(b"bad frame\n")
        record = observer.step()
        self.assertEqual(record["serial"]["errors"], ["invalid_json"])
        self.assertFalse(record["serial"]["fresh"])
        self.assertEqual(record["decision"]["intent"]["action"], "STOP")

    def test_distance_above_the_navigation_sensor_model_is_not_clearance(self):
        observer = self.observer()
        self.start(observer)
        self.clock.now = 400
        self.feed(4, distance=3500)
        record = observer.step()
        self.assertEqual(record["serial"]["frames"][0]["samples"]["distance"]["value"], 3500)
        self.assertEqual(record["decision"]["reason"], "clearance_unknown")
        self.assertEqual(record["decision"]["intent"]["action"], "STOP")

    def test_node_reboot_latches_even_if_new_telemetry_arrives_same_poll(self):
        observer = self.observer()
        self.start(observer)
        self.transport.incoming(encode(hello(boot="boot-b2")))
        self.feed(2, boot="boot-b2")
        record = observer.step()
        self.assertEqual(record["decision"]["reason"], "node_reboot")
        self.clock.now += 300
        self.feed(3, boot="boot-b2")
        self.assertEqual(observer.step()["decision"]["state"], "FAULT")
        self.assertEqual(self.transport.written, [])

    def test_simulated_inputs_are_rejected_by_live_path(self):
        from gateway.rover_v1.live_navigation import LiveNavigationObserver
        with self.assertRaisesRegex(ValueError, "simulated"):
            LiveNavigationObserver(FakeTransport(), clock_ms=self.clock)
        observer = self.observer()
        self.feed(2, simulated=True)
        self.feed(3)
        record = observer.step()
        self.assertEqual(record["decision"]["reason"], "simulated_telemetry")
        self.assertEqual([frame["seq"] for frame in record["serial"]["frames"]], [3])
        self.assertEqual(record["decision"]["intent"]["action"], "STOP")
        self.assertEqual(self.transport.written, [])

    def test_reports_active_node_and_never_attempts_to_override_it(self):
        observer = self.observer()
        self.start(observer)
        self.transport.incoming(encode(status(4, "other-client", action="FORWARD")))
        record = observer.step()
        self.assertEqual(record["fault"], "node_reports_motion_enabled")
        self.assertEqual(record["decision"]["intent"]["action"], "STOP")
        self.assertEqual(self.transport.written, [])

    def test_vision_failure_is_visible_as_stop_and_preserves_sensor_trace(self):
        def detector(frame):
            if frame.frame_id > 3:
                raise RuntimeError("vision unavailable")
            return ()

        observer = self.observer(detector)
        self.start(observer)
        self.feed(4)
        record = observer.step()
        self.assertEqual(record["camera"]["health"], "vision_error")
        self.assertEqual(record["decision"]["state"], "FAULT")
        self.assertEqual(record["decision"]["intent"]["action"], "STOP")
        self.assertEqual(record["serial"]["frames"][0]["seq"], 4)
        self.assertEqual(self.transport.written, [])


class ObserveCliTests(unittest.TestCase):
    def cli(self, *args):
        with patch("sys.argv", ["run-gateway-v1.py", *args]), self.assertRaises(SystemExit) as exit:
            runpy.run_path(str(ROOT / "scripts/run-gateway-v1.py"), run_name="__main__")
        return exit.exception.code

    def test_observation_opens_read_only_transport_and_returns_local_json_lines(self):
        transport = SensorInput()
        message = telemetry()
        message["simulated"] = False
        transport.incoming(encode(message))
        output = io.StringIO()
        with patch("sys.stdout", output), patch(
            "gateway.rover_v1.live_navigation.PySerialTransport", return_value=transport
        ) as open_serial:
            self.assertEqual(self.cli("--live-observe", "--serial-port", "/dev/test-rover",
                                      "--seconds", "0.02"), 0)
        open_serial.assert_called_once_with("/dev/test-rover", read_only=True)
        records = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(records[0]["format"], 1)
        self.assertEqual(records[1]["serial"]["frames"], [message])
        self.assertIsNone(records[1]["decision"])
        self.assertEqual(records[-1]["real_telemetry_frames"], 1)
        self.assertTrue(transport.closed)
        self.assertEqual(transport.written, [])

    def test_no_physical_telemetry_exits_nonzero_with_a_summary(self):
        transport = SensorInput()
        output = io.StringIO()
        with patch("sys.stdout", output), patch(
            "gateway.rover_v1.live_navigation.PySerialTransport", return_value=transport
        ):
            self.assertEqual(self.cli("--live-observe", "--serial-port", "/dev/test-rover",
                                      "--seconds", "0.001"), 1)
        self.assertEqual(json.loads(output.getvalue().splitlines()[-1])["fault"],
                         "no_live_telemetry")
        self.assertTrue(transport.closed)
        self.assertEqual(transport.written, [])

    def test_active_camera_fault_surfaces_in_summary_and_closes_inputs(self):
        transport = SensorInput()
        message = telemetry()
        message["simulated"] = False
        transport.incoming(encode(message))
        camera = Mock(simulated=False)
        def capture():
            if camera.capture.call_count == 1:
                return Frame(1, time.monotonic_ns() // 1_000_000, 1, 1, b"\xff\xff\xff")
            raise OSError("CSI disconnected")

        camera.capture.side_effect = capture
        output = io.StringIO()
        with (
            patch("sys.stdout", output),
            patch.dict("sys.modules", {"cv2": Mock(), "numpy": Mock()}),
            patch("gateway.rover_v1.live_navigation.PySerialTransport", return_value=transport),
            patch("gateway.rover_v1.live_camera.PicameraSource", return_value=camera),
            patch("gateway.rover_v1.vision.OpenCvSymbolDetector", return_value=lambda frame: ()),
        ):
            args = ("--live-observe", "--serial-port", "/dev/test-rover", "--target",
                    "red_triangle", "--seconds", "0.05", "--period-ms", "10")
            self.assertEqual(self.cli(*args), 1)
        summary = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(summary["fault"], "camera_error")
        self.assertEqual(summary["decision"]["state"], "FAULT")
        camera.close.assert_called_once_with()
        self.assertTrue(transport.closed)
        self.assertEqual(transport.written, [])

    def test_motion_flags_refused_before_any_serial_open(self):
        with patch("sys.stderr", io.StringIO()), patch(
            "gateway.rover_v1.serial_bridge.PySerialTransport"
        ) as open_serial:
            self.assertEqual(self.cli("--live-observe", "--allow-motion"), 2)
        open_serial.assert_not_called()


class ReadOnlySerialTests(unittest.TestCase):
    def test_read_only_transport_cannot_send_any_bytes(self):
        port = Mock()
        serial = SimpleNamespace(Serial=Mock(return_value=port))
        with patch.dict("sys.modules", {"serial": serial}):
            transport = PySerialTransport("/dev/test-rover", read_only=True)
        serial.Serial.assert_called_once_with(
            port=None, baudrate=115200, bytesize=8, parity="N", stopbits=1,
            timeout=0, write_timeout=0.05, exclusive=True,
        )
        self.assertFalse(port.rts)
        self.assertFalse(port.dtr)
        port.open.assert_called_once_with()
        port.reset_input_buffer.assert_called_once_with()
        with self.assertRaisesRegex(BridgeError, "read_only"):
            transport.write(b"command")
        port.write.assert_not_called()
        transport.close()
        port.close.assert_called_once_with()
