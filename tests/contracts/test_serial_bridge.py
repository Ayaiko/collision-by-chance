"""Behaviour of the Pi-side USB serial bridge with a fake transport and fake clock.
No serial port, no motor: the bridge only frames, validates and correlates."""
import unittest

from gateway.rover_v1.serial_bridge import (BridgeError, FakeTransport, SerialBridge,
                                            discover_port)
from gateway.rover_v1.serial_contract import encode


def hello(seq=1, boot="boot-a1", up=10):
    return dict(v=1, device_id="rover01", boot_id=boot, seq=seq, uptime_ms=up, type="hello",
                motor_enabled=False)


def telemetry(seq=2, boot="boot-a1", up=1000):
    def s(v): return dict(valid=True, sample_ms=up, value=v, reason=None)
    imu = {**{f"accel_{a}_ms2": 0.0 for a in "xyz"}, **{f"gyro_{a}_rad_s": 0.0 for a in "xyz"},
           "roll_deg": 0.0, "pitch_deg": 0.0}
    return dict(v=1, device_id="rover01", boot_id=boot, seq=seq, uptime_ms=up, type="telemetry",
                simulated=True, samples=dict(distance=s(800), motion=s(imu), light=s(1400),
                                             obstacle=s(False)))


def status(seq, command_id, accepted=True, action="STOP", session="s1", reason="armed_no_motion",
           boot="boot-a1"):
    return dict(v=1, device_id="rover01", boot_id=boot, seq=seq, uptime_ms=1000 + seq,
                type="status", command_id=command_id, session_id=session, accepted=accepted,
                actual_action=action, motor_enabled=action != "STOP", reason=reason)


def arm(seq=1, observed=2, session="s1", cid="c1", boot="boot-a1"):
    return dict(v=1, type="arm", boot_id=boot, session_id=session, command_id=cid, seq=seq,
                observed_seq=observed)


def drive(seq=2, observed=2, session="s1", cid="c2", boot="boot-a1"):
    return dict(v=1, type="drive", boot_id=boot, session_id=session, command_id=cid, seq=seq,
                observed_seq=observed, action="FORWARD", speed_pct=20, ttl_ms=300)


STOP = dict(v=1, type="stop", command_id="stop1")


class Clock:
    def __init__(self): self.now = 0
    def __call__(self): return self.now


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.t = FakeTransport()
        self.clock = Clock()
        self.b = SerialBridge(self.t, self.clock, link_timeout_ms=500)

    def feed(self, *messages, raw=b""):
        self.t.incoming(b"".join(encode(m) for m in messages) + raw)
        return self.b.poll()

    def kinds(self, events):
        return [e[0] for e in events]

    def armed(self):
        self.feed(hello(), telemetry())
        self.b.send(arm())
        self.feed(status(3, "c1"))
        self.assertTrue(self.b.session_armed)

    # --- framing and identity -------------------------------------------------
    def test_frames_are_reported_with_pi_receipt_time(self):
        self.clock.now = 42
        events = self.feed(hello(), telemetry())
        self.assertEqual(self.kinds(events), ["link", "frame", "frame"])
        self.assertEqual(events[0][1], True)
        self.assertEqual(self.b.latest_telemetry["seq"], 2)
        self.assertEqual(self.b.latest_received_ms, 42)
        self.assertEqual(self.b.boot_id, "boot-a1")

    def test_poll_drains_more_than_one_read_chunk(self):
        # Regression: a single bounded read (512 B) left the 2nd frame buffered.
        from gateway.rover_v1.serial_bridge import READ_CHUNK
        wire = b"".join(encode(telemetry(seq=s, up=1000 + s)) for s in range(2, 8))
        self.assertGreater(len(wire), 2 * READ_CHUNK)
        self.t.incoming(wire)
        frames = [e for e in self.b.poll() if e[0] == "frame"]
        self.assertEqual(len(frames), 6)

    def test_chunked_input(self):
        wire = encode(hello()) + encode(telemetry())
        frames = []
        for i in range(0, len(wire), 5):
            self.t.incoming(wire[i:i + 5])
            frames += [e for e in self.b.poll() if e[0] == "frame"]
        self.assertEqual(len(frames), 2)

    def test_malformed_line_is_reported_and_later_frames_survive(self):
        events = self.feed(raw=b"ESP32 debug text\n" + encode(hello()))
        self.assertIn(("error", "invalid_json"), events)
        self.assertEqual(self.b.boot_id, "boot-a1")

    def test_node_must_not_send_command_frames(self):
        events = self.feed(hello(), arm())
        self.assertIn(("error", "unexpected_frame_type"), events)

    def test_duplicate_or_old_seq_is_rejected(self):
        self.feed(hello(), telemetry(seq=5))
        events = self.feed(telemetry(seq=5, up=1100), telemetry(seq=4, up=1200))
        self.assertEqual(events.count(("error", "stale_seq")), 2)
        self.assertEqual(self.b.latest_telemetry["seq"], 5)

    def test_reboot_resets_sequence_and_revokes_session(self):
        self.armed()
        events = self.feed(hello(seq=1, boot="boot-b2"))
        self.assertIn(("reboot", "boot-a1", "boot-b2"), events)
        self.assertFalse(self.b.session_armed)
        self.assertIsNone(self.b.latest_telemetry)
        self.assertEqual(self.b.boot_id, "boot-b2")

    # --- link health ----------------------------------------------------------
    def test_link_lost_after_silence_revokes_session(self):
        self.armed()
        self.clock.now = 499
        self.assertNotIn(("link", False), self.b.poll())
        self.clock.now = 500
        self.assertIn(("link", False), self.b.poll())
        self.assertFalse(self.b.connected)
        self.assertFalse(self.b.session_armed)

    def test_transport_error_resets_parser_and_session(self):
        self.armed()
        self.t.incoming(b'{"v":1,"type":"hel')  # partial frame left in buffer
        self.b.poll()
        self.t.fail_next_read = OSError("device unplugged")
        events = self.b.poll()
        self.assertIn(("link", False), events)
        self.assertIn(("error", "transport_read_failed"), events)
        self.assertFalse(self.b.session_armed)
        # Parser was cleared: the stale partial line must not merge with new data.
        events = self.feed(hello(seq=1, boot="boot-c3"))
        self.assertNotIn(("error", "invalid_json"), events)
        self.assertEqual(self.b.boot_id, "boot-c3")

    # --- command path ---------------------------------------------------------
    def test_drive_refused_before_arm_acknowledged(self):
        self.feed(hello(), telemetry())
        self.b.send(arm())
        with self.assertRaises(BridgeError) as ctx:
            self.b.send(drive())
        self.assertEqual(str(ctx.exception), "session_not_armed")
        self.assertEqual(len(self.t.written), 1)  # only the arm went out

    def test_arm_requires_known_boot_and_connection(self):
        with self.assertRaises(BridgeError):
            self.b.send(arm())
        self.assertEqual(self.t.written, [])

    def test_arm_for_wrong_boot_is_refused(self):
        self.feed(hello(), telemetry())
        with self.assertRaises(BridgeError) as ctx:
            self.b.send(arm(boot="boot-old"))
        self.assertEqual(str(ctx.exception), "wrong_boot")

    def test_rejected_arm_status_does_not_arm(self):
        self.feed(hello(), telemetry())
        self.b.send(arm())
        self.feed(status(3, "c1", accepted=False, session=None, reason="unsafe_or_stale"))
        self.assertFalse(self.b.session_armed)

    def test_status_for_other_command_does_not_arm(self):
        self.feed(hello(), telemetry())
        self.b.send(arm())
        self.feed(status(3, "other"))
        self.assertFalse(self.b.session_armed)

    def test_drive_after_ack_is_written_once_without_queueing(self):
        self.armed()
        self.b.send(drive())
        self.assertEqual(self.t.written[-1], encode(drive()))
        self.assertEqual(len(self.t.written), 2)

    def test_drive_seq_must_increase(self):
        self.armed()
        self.b.send(drive(seq=2))
        with self.assertRaises(BridgeError) as ctx:
            self.b.send(drive(seq=2, cid="c3"))
        self.assertEqual(str(ctx.exception), "non_increasing_seq")

    def test_drive_for_other_session_is_refused(self):
        self.armed()
        with self.assertRaises(BridgeError):
            self.b.send(drive(session="s9"))

    def test_node_reported_stop_revokes_session(self):
        self.armed()
        self.b.send(drive())
        self.feed(status(4, "c2", action="FORWARD", reason="accepted"))
        self.assertTrue(self.b.session_armed)
        self.feed(status(5, None, accepted=False, session=None, reason="lease_expired"))
        self.assertFalse(self.b.session_armed)

    def test_stop_always_sent_and_revokes_session(self):
        self.armed()
        self.b.send(STOP)
        self.assertEqual(self.t.written[-1], encode(STOP))
        self.assertFalse(self.b.session_armed)

    def test_stop_sent_even_when_disconnected(self):
        self.b.send(STOP)
        self.assertEqual(self.t.written, [encode(STOP)])

    def test_invalid_command_never_reaches_wire(self):
        self.armed()
        bad = dict(drive(), speed_pct=500)
        with self.assertRaises(Exception):
            self.b.send(bad)
        self.assertEqual(len(self.t.written), 1)

    def test_write_failure_revokes_session(self):
        self.armed()
        self.t.fail_next_write = OSError("io")
        with self.assertRaises(BridgeError):
            self.b.send(drive())
        self.assertFalse(self.b.session_armed)


class DiscoveryTests(unittest.TestCase):
    def test_prefers_by_id(self):
        found = {"/dev/serial/by-id/*": ["/dev/serial/by-id/usb-Espressif_x"],
                 "/dev/ttyACM*": ["/dev/ttyACM0"]}
        self.assertEqual(discover_port(lambda p: found.get(p, [])),
                         "/dev/serial/by-id/usb-Espressif_x")

    def test_falls_back_to_single_tty(self):
        self.assertEqual(discover_port(lambda p: ["/dev/ttyACM0"] if p == "/dev/ttyACM*" else []),
                         "/dev/ttyACM0")

    def test_ambiguous_or_missing_ports_are_errors(self):
        with self.assertRaises(BridgeError):
            discover_port(lambda p: [])
        with self.assertRaises(BridgeError):
            discover_port(lambda p: ["/dev/ttyUSB0", "/dev/ttyUSB1"] if p == "/dev/ttyUSB*" else [])


if __name__ == "__main__":
    unittest.main()
