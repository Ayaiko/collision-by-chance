"""Software integration: real Mosquitto + real paho clients + simulated node (IF-06/14/15).

Starts a throw-away broker with the generated v1 config on a random loopback
port. Skipped (not a pass) when mosquitto or paho-mqtt is missing. This is not
hardware evidence: the node is SimulatedNodeTransport driven by the oracle.
"""
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from gateway.rover_v1 import broker_config as bc
from gateway.rover_v1.events import TOPICS

try:
    import paho.mqtt.client as mqtt
except ImportError:  # pragma: no cover
    mqtt = None


def find(tool, *extra):
    for candidate in (shutil.which(tool), *extra):
        if candidate and os.path.exists(candidate):
            return candidate
    return None


MOSQUITTO = find("mosquitto", "/opt/homebrew/sbin/mosquitto", "/usr/sbin/mosquitto",
                 "/usr/local/sbin/mosquitto")
PASSWD = find("mosquitto_passwd", "/opt/homebrew/bin/mosquitto_passwd", "/usr/bin/mosquitto_passwd")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Observer:
    def __init__(self, profile, topic="rover/v1/#", password=None):
        self.messages, self.rc = [], None
        self.connected, self.subscribed = threading.Event(), threading.Event()
        self.client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"obs-{os.getpid()}-{id(self)}")
        self.client.username_pw_set(profile["username"], password or profile["password"])
        self.client.on_connect = self._on_connect
        self.client.on_subscribe = lambda *a: self.subscribed.set()
        self.client.on_message = lambda c, u, m: self.messages.append((m.topic, m.payload, m.qos))
        self.topic = topic
        self.client.connect(profile["host"], profile["port"], 30)
        self.client.loop_start()

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        self.rc = reason_code.value if hasattr(reason_code, "value") else reason_code
        if self.rc == 0:
            client.subscribe(self.topic, qos=1)
        self.connected.set()

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()


@unittest.skipUnless(MOSQUITTO and PASSWD and mqtt,
                     "mosquitto / mosquitto_passwd / paho-mqtt missing (SKIPPED, not a pass)")
class MosquittoE2ETest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.port = free_port()
        files = bc.write_broker_files(root / "etc", root / "profiles",
                                      hash_passwords=bc.mosquitto_passwd_hasher(PASSWD),
                                      port=cls.port,
                                      conf_extra=("persistence false", "log_dest stderr"))
        cls.profiles = files["profiles"]
        cls.broker = subprocess.Popen([MOSQUITTO, "-c", str(files["conf"])],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                socket.create_connection(("127.0.0.1", cls.port), 0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        else:
            cls.broker.kill()
            raise RuntimeError("mosquitto did not start: " + cls.broker.stderr.read().decode())

    @classmethod
    def tearDownClass(cls):
        cls.broker.terminate()
        try:
            cls.broker.wait(5)
        except subprocess.TimeoutExpired:
            cls.broker.kill()
        cls.broker.stderr.close()
        cls.tmp.cleanup()

    def observer(self, **kw):
        obs = Observer(self.profiles["observer"], **kw)
        self.addCleanup(obs.close)
        self.assertTrue(obs.connected.wait(5))
        return obs

    def test_simulated_mission_flows_through_real_broker_to_subscriber_and_cloud(self):
        from gateway.rover_v1.mqtt_adapter import make_bus
        from gateway.rover_v1.runner import build

        obs = self.observer()
        self.assertEqual(obs.rc, 0)
        self.assertTrue(obs.subscribed.wait(5))
        bus = make_bus(self.profiles["gateway"], client_id="e2e-gateway")
        bus.start()
        deadline = time.monotonic() + 5
        while not bus.connected and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(bus.connected, bus.stats)

        cloud = []
        gw = build(simulate=True, bus=bus, sim_target="green_circle", allow_motion=True,
                   cloud_sender=lambda d, b: cloud.extend((d, e) for e in b),
                   env_period_ms=500, background_cloud=True, cloud_downsample_ms=0)
        gw.flusher.period_s = 0.1
        gw.flusher.start()
        try:
            gw.run(seconds=2.5, period_ms=20)
        finally:
            gw.close()
        time.sleep(0.3)  # let QoS1 deliveries arrive

        topics = {t for t, _, _ in obs.messages}
        expected = {"rover/v1/device/heartbeat", "rover/v1/node/distance", "rover/v1/node/motion",
                    "rover/v1/node/light", "rover/v1/node/obstacle", "rover/v1/control/status",
                    "rover/v1/gateway/environment", "rover/v1/gateway/ir",
                    "rover/v1/mission/status"}
        self.assertLessEqual(expected, topics, f"missing {expected - topics}; stats {bus.stats}")
        for topic, payload, qos in obs.messages:
            data = json.loads(payload)
            self.assertLessEqual(set(TOPICS[topic]["fields"]), set(data), topic)
            self.assertTrue(data["simulated"], topic)
        motion_status = [json.loads(p) for t, p, _ in obs.messages
                         if t == "rover/v1/control/status"]
        self.assertTrue(any(s["actual_action"] == "FORWARD" for s in motion_status))
        self.assertEqual(motion_status[-1]["actual_action"], "STOP")  # close() stops the node
        self.assertEqual(gw.transport.gate.action, "STOP")
        self.assertEqual({d for d, _ in cloud}, {"rover01", "gateway01"})
        self.assertEqual(bus.stats["dropped_error"], 0)

    def test_acl_blocks_observer_writes_and_gateway_command_topic(self):
        watcher = self.observer()
        self.assertTrue(watcher.subscribed.wait(5))

        def publisher(profile, client_id):
            c = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                            client_id=client_id)
            ready = threading.Event()
            c.on_connect = lambda *a: ready.set()
            c.username_pw_set(profile["username"], profile["password"])
            c.connect("127.0.0.1", self.port, 30)
            c.loop_start()
            self.addCleanup(c.loop_stop)
            self.addCleanup(c.disconnect)
            self.assertTrue(ready.wait(5), f"{client_id} did not connect")
            return c

        obs_pub = publisher(self.profiles["observer"], "acl-observer")
        gw_pub = publisher(self.profiles["gateway"], "acl-gateway")
        obs_pub.publish("rover/v1/node/distance", '{"forged":true}', qos=1).wait_for_publish(3)
        gw_pub.publish("rover/v1/control/command", '{"action":"FORWARD"}', qos=1).wait_for_publish(3)
        gw_pub.publish("rover/v1/mission/status", '{"probe":true}', qos=1).wait_for_publish(3)
        deadline = time.monotonic() + 3  # the allowed probe proves delivery has caught up
        while time.monotonic() < deadline and not any(
                p == b'{"probe":true}' for _, p, _ in watcher.messages):
            time.sleep(0.02)
        time.sleep(0.2)
        got = [(t, p) for t, p, _ in watcher.messages]
        self.assertIn(("rover/v1/mission/status", b'{"probe":true}'), got)  # allowed path works
        self.assertNotIn("rover/v1/control/command", [t for t, _ in got])
        self.assertNotIn(b'{"forged":true}', [p for _, p in got])

    def test_wrong_password_and_anonymous_are_refused(self):
        bad = Observer(self.profiles["observer"], password="wrong-password")
        self.addCleanup(bad.close)
        self.assertTrue(bad.connected.wait(5), "no CONNACK")
        self.assertIsNotNone(bad.rc)
        self.assertNotEqual(bad.rc, 0)

        anon = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                           client_id="anon")
        result = {}
        done = threading.Event()

        def on_connect(c, u, f, rc, p):
            result["rc"] = rc.value if hasattr(rc, "value") else rc
            done.set()
        anon.on_connect = on_connect
        anon.connect("127.0.0.1", self.port, 30)
        anon.loop_start()
        self.addCleanup(anon.loop_stop)
        self.assertTrue(done.wait(5), "no CONNACK")
        self.assertIsNotNone(result.get("rc"))
        self.assertNotEqual(result["rc"], 0)


if __name__ == "__main__":
    unittest.main()
