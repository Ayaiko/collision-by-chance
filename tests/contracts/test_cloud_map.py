"""MQTT payload -> ThingsBoard device telemetry mapping (IF-15, open question #23)."""
import unittest

from gateway.rover_v1 import cloud_map as cm
from gateway.rover_v1.events import TOPICS, EventMapper

FRAME = {"v": 1, "device_id": "rover01", "boot_id": "b1", "seq": 9, "uptime_ms": 1000,
         "type": "telemetry", "simulated": True, "samples": {
             "distance": {"valid": True, "sample_ms": 995, "value": 800, "reason": None},
             "motion": {"valid": True, "sample_ms": 996, "value": {
                 "accel_x_ms2": 0.1, "accel_y_ms2": 0.0, "accel_z_ms2": 9.8, "gyro_x_rad_s": 0.0,
                 "gyro_y_rad_s": 0.0, "gyro_z_rad_s": 0.0, "roll_deg": 1.0, "pitch_deg": -1.0},
                 "reason": None},
             "light": {"valid": False, "sample_ms": 990, "value": None, "reason": "disconnected"},
             "obstacle": {"valid": True, "sample_ms": 998, "value": False, "reason": None}}}


def mapper():
    ids = iter(range(1, 1000))
    return EventMapper(lambda: 1_700_000_000_000, lambda: f"e{next(ids)}")


class CloudMapTest(unittest.TestCase):
    def test_every_topic_routed_to_one_of_the_two_devices(self):
        self.assertEqual(set(cm.DEVICE_TOPICS), set(TOPICS))
        self.assertEqual(set(cm.DEVICE_TOPICS.values()), {"rover01", "gateway01"})

    def test_cloud_keys_are_unique_per_device(self):
        for device in ("rover01", "gateway01"):
            owners = {}
            for topic, dev in cm.DEVICE_TOPICS.items():
                if dev != device:
                    continue
                # `simulated` is intentionally shared: one flag per device for the latest data.
                for key in set(cm.cloud_keys(topic)) - set(cm.EXTRA_KEYS):
                    self.assertNotIn(key, owners, f"{key} from {topic} and {owners.get(key)}")
                    owners[key] = topic

    def test_colliding_fields_get_topic_prefix_unique_fields_keep_name(self):
        events = dict(mapper().from_frame(FRAME))
        device, event_id, ts, values = cm.cloud_entry("rover/v1/node/light",
                                                      events["rover/v1/node/light"])
        self.assertEqual((device, event_id, ts), ("rover01", "e3", 1_700_000_000_000))
        # ThingsBoard has no null: missing readings are omitted, validity says why.
        self.assertEqual(values, {"light_valid": False, "light_sample_ms": 990,
                                  "light_reason": "disconnected", "simulated": True})

    def test_status_reason_is_prefixed_and_mission_reason_kept(self):
        self.assertIn("status_reason", cm.cloud_keys("rover/v1/control/status"))
        self.assertIn("reason", cm.cloud_keys("rover/v1/mission/status"))
        self.assertIn("environment_valid", cm.cloud_keys("rover/v1/gateway/environment"))
        self.assertIn("detection_valid", cm.cloud_keys("rover/v1/ai/detection"))

    def test_transport_metadata_not_sent_as_telemetry(self):
        _, _, _, values = cm.cloud_entry("rover/v1/node/distance",
                                         dict(mapper().from_frame(FRAME))["rover/v1/node/distance"])
        for meta in ("device_id", "event_id", "received_utc_ms", "seq", "uptime_ms", "boot_id"):
            self.assertNotIn(meta, values)

    def test_heartbeat_keeps_boot_id_because_it_is_a_contract_field(self):
        topic, payload = mapper().link_lost("rover01", "b1")
        _, _, _, values = cm.cloud_entry(topic, payload)
        self.assertEqual(values, {"connected": False, "boot_id": "b1", "simulated": False})

    def test_no_null_values_are_sent(self):
        for topic, payload in mapper().from_frame(FRAME):
            _, _, _, values = cm.cloud_entry(topic, payload)
            self.assertNotIn(None, values.values(), topic)

    def test_unknown_topic_rejected(self):
        with self.assertRaises(ValueError):
            cm.cloud_entry("rover/node/distance", {"event_id": "x", "received_utc_ms": 1})


if __name__ == "__main__":
    unittest.main()
