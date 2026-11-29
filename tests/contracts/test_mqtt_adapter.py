"""MqttEventBus (IF-14): real-broker adapter behaviour with an injected fake paho client."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from gateway.rover_v1 import mqtt_adapter as m
from gateway.rover_v1.events import EventPublisher


class Info:
    def __init__(self, rc):
        self.rc = rc


class FakePaho:
    """Records calls the adapter makes on a paho.mqtt.client.Client."""

    def __init__(self, publish_rc=0):
        self.calls, self.published, self.subscriptions = [], [], []
        self.publish_rc = publish_rc
        self.online = False
        self.on_connect = self.on_disconnect = None

    def username_pw_set(self, username, password):
        self.calls.append(("auth", username, password))

    def reconnect_delay_set(self, min_delay, max_delay):
        self.calls.append(("reconnect", min_delay, max_delay))

    def max_queued_messages_set(self, n):
        self.calls.append(("max_queued", n))

    def max_inflight_messages_set(self, n):
        self.calls.append(("max_inflight", n))

    def connect_async(self, host, port, keepalive):
        self.calls.append(("connect_async", host, port, keepalive))

    def loop_start(self):
        self.calls.append(("loop_start",))

    def loop_stop(self):
        self.calls.append(("loop_stop",))

    def disconnect(self):
        self.calls.append(("disconnect",))

    def subscribe(self, *a, **k):  # must never be called
        self.subscriptions.append((a, k))

    def publish(self, topic, payload, qos, retain):
        # paho 2.1: offline publish returns MQTT_ERR_NO_CONN (4); QoS>0 stays queued.
        self.published.append((topic, payload, qos, retain))
        return Info(self.publish_rc if self.online else 4)

    # simulate broker callbacks (paho callback API v2 signatures)
    def broker_up(self, rc=0):
        self.online = rc == 0
        self.on_connect(self, None, {}, rc, None)

    def broker_down(self):
        self.online = False
        self.on_disconnect(self, None, {}, 7, None)


def bus(fake=None, **kw):
    fake = fake or FakePaho()
    args = dict(host="127.0.0.1", port=1883, username="rover-gateway", password="pw")
    args.update(kw)
    return m.MqttEventBus(fake, **args), fake


class ConnectTest(unittest.TestCase):
    def test_start_configures_auth_reconnect_queue_and_connects_async(self):
        b, f = bus(max_queued=50)
        b.start()
        names = [c[0] for c in f.calls]
        self.assertIn(("auth", "rover-gateway", "pw"), f.calls)
        self.assertIn(("max_queued", 50), f.calls)
        self.assertIn(("connect_async", "127.0.0.1", 1883, 30), f.calls)
        self.assertLess(names.index("auth"), names.index("connect_async"))
        self.assertEqual(names[-1], "loop_start")
        self.assertTrue(any(c[0] == "reconnect" for c in f.calls))

    def test_never_subscribes_to_anything(self):
        b, f = bus()
        b.start(); f.broker_up(); f.broker_down(); f.broker_up()
        self.assertEqual(f.subscriptions, [])
        self.assertFalse(hasattr(b, "subscribe"))

    def test_connection_state_follows_callbacks(self):
        b, f = bus()
        b.start()
        self.assertFalse(b.connected)
        f.broker_up()
        self.assertTrue(b.connected)
        f.broker_down()
        self.assertFalse(b.connected)

    def test_refused_connection_is_not_connected(self):
        b, f = bus()
        b.start(); f.broker_up(rc=5)  # not authorised
        self.assertFalse(b.connected)
        self.assertEqual(b.stats["last_connect_rc"], 5)

    def test_remote_host_refused_unless_explicitly_allowed(self):
        for host in ("192.168.1.20", "broker.example"):
            with self.assertRaises(m.MqttConfigError):
                bus(host=host)
        b, _ = bus(host="192.168.1.20", allow_remote=True)
        self.assertEqual(b.host, "192.168.1.20")
        for host in ("127.0.0.1", "localhost", "::1"):
            bus(host=host)

    def test_credentials_required(self):
        with self.assertRaises(m.MqttConfigError):
            bus(username="")
        with self.assertRaises(m.MqttConfigError):
            bus(password="")

    def test_stop_waits_for_last_message_before_disconnecting(self):
        waited = []

        class Tracked(Info):
            def wait_for_publish(self, timeout):
                waited.append(timeout)
        f = FakePaho()
        f.publish = lambda *a: Tracked(0)
        b, _ = bus(f)
        b.start(); f.broker_up()
        b.publish("rover/v1/mission/status", {"state": "STOPPED"}, qos=1)
        b.stop(flush_timeout_s=1.5)
        self.assertEqual(waited, [1.5])

    def test_stop_disconnects_and_stops_loop(self):
        b, f = bus()
        b.start(); b.stop()
        self.assertEqual([c[0] for c in f.calls[-2:]], ["disconnect", "loop_stop"])


class PublishTest(unittest.TestCase):
    def test_publishes_compact_json_with_given_qos(self):
        b, f = bus()
        b.start(); f.broker_up()
        self.assertTrue(b.publish("rover/v1/mission/status", {"state": "IDLE", "x": None}, qos=1))
        topic, payload, qos, retain = f.published[0]
        self.assertEqual((topic, qos, retain), ("rover/v1/mission/status", 1, False))
        self.assertEqual(json.loads(payload), {"state": "IDLE", "x": None})
        self.assertNotIn(" ", payload)

    def test_retain_is_rejected(self):
        b, f = bus()
        b.start(); f.broker_up()
        with self.assertRaises(ValueError):
            b.publish("rover/v1/mission/status", {}, qos=1, retain=True)
        self.assertEqual(f.published, [])

    def test_non_finite_numbers_are_rejected_not_sent(self):
        b, f = bus()
        b.start(); f.broker_up()
        with self.assertRaises(ValueError):
            b.publish("rover/v1/node/distance", {"distance_mm": float("nan")}, qos=0)
        self.assertEqual(f.published, [])

    def test_qos0_dropped_while_offline_qos1_handed_to_bounded_queue(self):
        b, f = bus()
        b.start()  # not connected yet
        self.assertFalse(b.publish("rover/v1/node/distance", {"distance_mm": 1}, qos=0))
        self.assertTrue(b.publish("rover/v1/mission/status", {"state": "IDLE"}, qos=1))
        self.assertEqual([p[0] for p in f.published], ["rover/v1/mission/status"])
        self.assertEqual(b.stats["dropped_offline"], 1)
        self.assertEqual((b.stats["queued_offline"], b.stats["dropped_error"]), (1, 0))

    def test_client_error_is_counted_never_raised(self):
        b, f = bus(FakePaho(publish_rc=15))  # MQTT_ERR_QUEUE_SIZE
        b.start(); f.broker_up()
        self.assertFalse(b.publish("rover/v1/mission/status", {"state": "IDLE"}, qos=1))
        self.assertEqual(b.stats["dropped_error"], 1)

    def test_client_exception_is_counted_never_raised(self):
        f = FakePaho()
        f.publish = lambda *a: (_ for _ in ()).throw(OSError("socket"))
        b, _ = bus(f)
        b.start(); f.broker_up()
        self.assertFalse(b.publish("rover/v1/mission/status", {"state": "IDLE"}, qos=1))
        self.assertEqual(b.stats["dropped_error"], 1)

    def test_event_publisher_qos_rules_reach_the_client(self):
        b, f = bus()
        b.start(); f.broker_up()
        pub = EventPublisher(b)
        pub.publish("rover/v1/node/distance", {"distance_mm": 400})
        pub.publish("rover/v1/ai/detection", {"label": "unknown"})
        self.assertEqual([(p[0], p[2], p[3]) for p in f.published],
                         [("rover/v1/node/distance", 0, False), ("rover/v1/ai/detection", 1, False)])

    def test_real_bus_is_not_labelled_simulated(self):
        b, _ = bus()
        self.assertFalse(b.simulated)


class CredentialsTest(unittest.TestCase):
    def write(self, data, mode):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = Path(d.name) / "mqtt.json"
        p.write_text(json.dumps(data))
        os.chmod(p, mode)
        return p

    def test_loads_private_profile(self):
        p = self.write({"host": "127.0.0.1", "port": 1883, "username": "u", "password": "p"}, 0o600)
        self.assertEqual(m.load_mqtt_profile(p),
                         {"host": "127.0.0.1", "port": 1883, "username": "u", "password": "p"})

    def test_group_or_world_readable_profile_refused(self):
        p = self.write({"host": "127.0.0.1", "port": 1883, "username": "u", "password": "p"}, 0o644)
        with self.assertRaisesRegex(m.MqttConfigError, "permissions"):
            m.load_mqtt_profile(p)

    def test_missing_fields_refused(self):
        p = self.write({"host": "127.0.0.1"}, 0o600)
        with self.assertRaises(m.MqttConfigError):
            m.load_mqtt_profile(p)


class PahoFactoryTest(unittest.TestCase):
    def test_factory_builds_v2_callback_client_when_paho_installed(self):
        try:
            import paho.mqtt.client as mqtt  # noqa: F401
        except ImportError:
            self.skipTest("paho-mqtt not installed (SKIPPED, not a pass)")
        client = m.paho_client("rover-gateway-test")
        self.assertEqual(client._callback_api_version, mqtt.CallbackAPIVersion.VERSION2)


if __name__ == "__main__":
    unittest.main()
