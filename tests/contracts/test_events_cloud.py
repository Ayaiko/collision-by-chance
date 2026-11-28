"""rover/v1 MQTT event mapping and the bounded, observation-only cloud sync queue."""
import json
import unittest
from pathlib import Path

from gateway.rover_v1.cloud_sync import CloudSync, thingsboard_payload
from gateway.rover_v1.events import (EventMapper, EventPublisher, FakeEventBus, TOPICS)

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / "shared/rover_v1/mqtt-topics.json").read_text())


def telemetry(seq=2, valid_distance=True):
    def s(v): return dict(valid=True, sample_ms=990, value=v, reason=None)
    imu = {"accel_x_ms2": 0.1, "accel_y_ms2": 0.0, "accel_z_ms2": 9.81, "gyro_x_rad_s": 0.0,
           "gyro_y_rad_s": 0.0, "gyro_z_rad_s": 0.02, "roll_deg": 1.0, "pitch_deg": None}
    dist = s(800) if valid_distance else dict(valid=False, sample_ms=980, value=None, reason="timeout")
    return dict(v=1, device_id="rover01", boot_id="b1", seq=seq, uptime_ms=1000, type="telemetry",
                simulated=True, samples=dict(distance=dist, motion=s(imu), light=s(1400),
                                             obstacle=s(False)))


STATUS = dict(v=1, device_id="rover01", boot_id="b1", seq=3, uptime_ms=1010, type="status",
              command_id="c2", session_id="s1", accepted=True, actual_action="FORWARD",
              motor_enabled=True, reason="accepted")
HELLO = dict(v=1, device_id="rover01", boot_id="b1", seq=1, uptime_ms=5, type="hello",
             motor_enabled=False)


class Ids:
    def __init__(self): self.n = 0
    def __call__(self):
        self.n += 1
        return f"e{self.n}"


class MappingTests(unittest.TestCase):
    def setUp(self):
        self.m = EventMapper(utc_ms=lambda: 1700000000000, event_id=Ids())

    def fields_ok(self, topic, payload, serial):
        spec = CONTRACT["topics"][topic]["fields"]
        expected = set(spec) | set(CONTRACT["common_fields"])
        if serial:
            expected |= set(CONTRACT["serial_source_fields"])
        self.assertEqual(set(payload), expected, topic)

    def test_topics_loaded_from_contract(self):
        self.assertEqual(set(TOPICS), set(CONTRACT["topics"]))
        self.assertFalse(any("command" in t for t in TOPICS))

    def test_telemetry_maps_to_four_node_topics(self):
        events = self.m.from_frame(telemetry())
        self.assertEqual([t for t, _ in events], ["rover/v1/node/distance", "rover/v1/node/motion",
                                                  "rover/v1/node/light", "rover/v1/node/obstacle"])
        for topic, payload in events:
            self.fields_ok(topic, payload, serial=True)
            self.assertTrue(payload["simulated"])
            self.assertEqual((payload["boot_id"], payload["seq"], payload["uptime_ms"]), ("b1", 2, 1000))
            self.assertEqual(payload["received_utc_ms"], 1700000000000)
        motion = dict(events)["rover/v1/node/motion"]
        self.assertEqual((motion["gyro_z_rad_s"], motion["pitch_deg"]), (0.02, None))
        self.assertEqual(dict(events)["rover/v1/node/distance"]["sample_ms"], 990)
        self.assertEqual(len({p["event_id"] for _, p in events}), 4)

    def test_invalid_sample_stays_null(self):
        d = dict(self.m.from_frame(telemetry(valid_distance=False)))["rover/v1/node/distance"]
        self.assertEqual((d["distance_mm"], d["valid"], d["reason"]), (None, False, "timeout"))

    def test_invalid_motion_nulls_every_field(self):
        t = telemetry()
        t["samples"]["motion"] = dict(valid=False, sample_ms=900, value=None, reason="disconnected")
        m = dict(self.m.from_frame(t))["rover/v1/node/motion"]
        self.fields_ok("rover/v1/node/motion", m, serial=True)
        self.assertTrue(all(m[k] is None for k in CONTRACT["topics"]["rover/v1/node/motion"]["fields"]
                            if k not in ("valid", "sample_ms", "reason")))

    def test_status_and_hello(self):
        (topic, p), = self.m.from_frame(STATUS)
        self.assertEqual(topic, "rover/v1/control/status")
        self.fields_ok(topic, p, serial=True)
        self.assertEqual((p["actual_action"], p["motor_enabled"], p["simulated"]), ("FORWARD", True, False))
        (topic, p), = self.m.from_frame(HELLO)
        self.assertEqual((topic, p["connected"]), ("rover/v1/device/heartbeat", True))
        self.fields_ok(topic, p, serial=True)

    def test_link_loss_heartbeat(self):
        topic, p = self.m.link_lost("rover01", "b1")
        self.assertEqual((topic, p["connected"], p["boot_id"]), ("rover/v1/device/heartbeat", False, "b1"))

    def test_gateway_and_mission_events(self):
        cases = {
            "rover/v1/gateway/environment": {"temperature_c": 25.0, "pressure_hpa": 1000.0, "valid": True},
            "rover/v1/gateway/ir": {"protocol": "NEC", "address": 0, "command": 69, "repeat": False,
                                    "event": "select"},
            "rover/v1/ai/detection": {"frame_id": 4, "label": "red_triangle", "confidence": 0.9,
                                      "bbox_xyxy": [1, 2, 3, 4], "inference_ms": 11.0, "fps": 8.0,
                                      "valid": True},
            "rover/v1/mission/status": {"mission_id": "m1", "state": "EXPLORE",
                                        "target_class": "red_triangle", "reason": "exploring"},
        }
        for topic, values in cases.items():
            with self.subTest(topic=topic):
                t, p = self.m.gateway_event(topic, "gateway01", values, simulated=True)
                self.fields_ok(t, p, serial=False)

    def test_gateway_event_rejects_wrong_fields_or_unknown_topic(self):
        with self.assertRaises(ValueError):
            self.m.gateway_event("rover/v1/gateway/environment", "gateway01",
                                 {"temperature_c": 1.0, "pressure_pa": 1.0, "valid": True},
                                 simulated=True)
        with self.assertRaises(ValueError):
            self.m.gateway_event("rover/v1/control/command", "gateway01", {}, simulated=True)
        with self.assertRaises(ValueError):
            self.m.gateway_event("rover/node/distance", "gateway01", {}, simulated=True)  # legacy untouched
        with self.assertRaises(TypeError):
            self.m.gateway_event("rover/v1/mission/status", "gateway01",
                                 {"mission_id": "m", "state": "IDLE", "target_class": None,
                                  "reason": "r"})  # simulated must be stated explicitly

    def test_command_frames_are_never_published(self):
        with self.assertRaises(ValueError):
            self.m.from_frame(dict(v=1, type="stop", command_id="x"))

    def test_publisher_qos_and_no_retain(self):
        bus = FakeEventBus()
        pub = EventPublisher(bus)
        for topic, payload in self.m.from_frame(telemetry()) + self.m.from_frame(STATUS):
            pub.publish(topic, payload)
        self.assertTrue(bus.simulated)
        self.assertTrue(all(not m["retain"] for m in bus.messages))
        qos = {m["topic"]: m["qos"] for m in bus.messages}
        self.assertEqual(qos["rover/v1/node/distance"], 0)
        self.assertEqual(qos["rover/v1/control/status"], 1)


class Clock:
    def __init__(self): self.now = 0
    def __call__(self): return self.now


class CloudSyncTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.sent = []
        self.fail = False

        def sender(device_id, batch):
            if self.fail:
                raise OSError("network down")
            self.sent.append((device_id, [e["event_id"] for e in batch]))

        self.sync = CloudSync(sender, self.clock, max_items=5, max_bytes=10_000, downsample_ms=5000,
                              retry_initial_ms=1000, retry_max_ms=8000)

    def test_routine_telemetry_is_downsampled_per_device_and_topic(self):
        for i, t in enumerate((0, 1000, 4999, 5000)):
            self.clock.now = t
            self.sync.enqueue("rover01", f"d{i}", t, {"distance_mm": i}, topic="rover/v1/node/distance")
        self.sync.enqueue("rover01", "l0", 5000, {"light_raw": 1}, topic="rover/v1/node/light")
        self.assertEqual([e["event_id"] for e in self.sync.pending()], ["d0", "d3", "l0"])

    def test_events_are_never_downsampled(self):
        for i in range(3):
            self.sync.enqueue("gateway01", f"m{i}", i, {"state": "EXPLORE"}, topic="rover/v1/mission/status")
        self.assertEqual(len(self.sync.pending()), 3)

    def test_duplicate_event_ids_ignored(self):
        self.sync.enqueue("gateway01", "m1", 0, {"state": "X"}, topic="rover/v1/mission/status")
        self.sync.enqueue("gateway01", "m1", 0, {"state": "X"}, topic="rover/v1/mission/status")
        self.assertEqual(len(self.sync.pending()), 1)

    def test_bounded_by_count_drops_oldest_telemetry_first(self):
        self.sync.enqueue("gateway01", "ev0", 0, {"state": "A"}, topic="rover/v1/mission/status")
        for i in range(6):
            self.clock.now = i * 5000
            self.sync.enqueue("rover01", f"t{i}", i * 5000, {"distance_mm": i}, topic="rover/v1/node/distance")
        ids = [e["event_id"] for e in self.sync.pending()]
        self.assertEqual(len(ids), 5)
        self.assertIn("ev0", ids)
        self.assertNotIn("t0", ids)
        self.assertEqual(self.sync.dropped, 2)

    def test_bounded_by_bytes(self):
        sync = CloudSync(lambda d, b: None, self.clock, max_items=100, max_bytes=300, downsample_ms=0)
        for i in range(10):
            sync.enqueue("gateway01", f"m{i}", i, {"blob": "x" * 50}, topic="rover/v1/mission/status")
        self.assertLessEqual(sync.pending_bytes(), 300)
        self.assertGreater(sync.dropped, 0)
        self.assertEqual(sync.pending()[-1]["event_id"], "m9")  # newest kept

    def test_flush_groups_per_device_and_removes_on_success(self):
        self.sync.enqueue("rover01", "a", 0, {"distance_mm": 1}, topic="rover/v1/node/distance")
        self.sync.enqueue("gateway01", "b", 0, {"state": "X"}, topic="rover/v1/mission/status")
        self.sync.flush()
        self.assertEqual(sorted(self.sent), [("gateway01", ["b"]), ("rover01", ["a"])])
        self.assertEqual(self.sync.pending(), [])

    def test_failure_keeps_items_and_backs_off(self):
        self.sync.enqueue("gateway01", "b", 0, {"state": "X"}, topic="rover/v1/mission/status")
        self.fail = True
        self.assertEqual(self.sync.flush(), "failed")
        self.assertEqual(len(self.sync.pending()), 1)
        self.fail = False
        self.clock.now = 999
        self.assertEqual(self.sync.flush(), "backoff")  # no hammering while backing off
        self.assertEqual(self.sent, [])
        self.clock.now = 1000
        self.assertEqual(self.sync.flush(), "sent")
        self.assertEqual(self.sent, [("gateway01", ["b"])])

    def test_backoff_grows_and_is_capped(self):
        self.fail = True
        self.sync.enqueue("gateway01", "b", 0, {"state": "X"}, topic="rover/v1/mission/status")
        delays = []
        for _ in range(6):
            self.sync.flush()
            delays.append(self.sync.next_attempt_ms - self.clock.now)
            self.clock.now = self.sync.next_attempt_ms
        self.assertEqual(delays, [1000, 2000, 4000, 8000, 8000, 8000])

    def test_enqueue_never_calls_sender(self):
        calls = []
        sync = CloudSync(lambda d, b: calls.append(1), self.clock)
        sync.enqueue("rover01", "a", 0, {"distance_mm": 1}, topic="rover/v1/node/distance")
        self.assertEqual(calls, [])

    def test_no_command_path(self):
        for name in ("subscribe", "on_rpc", "handle_command", "rpc"):
            self.assertFalse(hasattr(self.sync, name))

    def test_thingsboard_payload_uses_original_timestamps(self):
        batch = [{"event_id": "a", "utc_ms": 1700000000123, "values": {"distance_mm": 800, "valid": True}}]
        self.assertEqual(thingsboard_payload(batch),
                         [{"ts": 1700000000123, "values": {"distance_mm": 800, "valid": True}}])


if __name__ == "__main__":
    unittest.main()
