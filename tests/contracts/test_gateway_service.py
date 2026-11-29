"""GatewayService: Pi wiring of bridge, adapters, mission, MQTT and cloud (IF-06/13/14/15)."""
import unittest

from gateway.rover_v1.cloud_sync import CloudSync
from gateway.rover_v1.events import EventMapper, EventPublisher, FakeEventBus
from gateway.rover_v1.interfaces import Detection, IRCode
from gateway.rover_v1.mission import CommandOwner, ForwardNavigator, MissionController
from gateway.rover_v1.pi_adapters import (CameraMonitor, FakeCamera, FakeEnvironmentSensor,
                                          FakeIRReceiver, IRMissionDecoder, load_keymap)
from gateway.rover_v1.serial_bridge import SerialBridge
from gateway.rover_v1.service import GatewayService, ServiceError
from gateway.rover_v1.sim_node import SimulatedNodeTransport

KEYMAP = load_keymap({"protocol": "SIM", "address": 0, "keys": {
    "0x1": "select_green_circle", "0x2": "select_red_triangle", "0x3": "select_blue_square",
    "0x10": "start", "0x11": "stop", "0x12": "reset"}})


def code(cmd, repeat=False):
    return IRCode("SIM", 0, cmd, repeat)


class Clock:
    def __init__(self, t=1000):
        self.t = t

    def __call__(self):
        return self.t


class Rig:
    def __init__(self, *, allow_motion=False, ir=(), camera=True, detector=None, live=False,
                 env=((24.0, 1008.0),) * 50, bus=None, node_kw=None):
        self.clock = Clock()
        self.node = SimulatedNodeTransport(self.clock, **(node_kw or {}))
        self.bridge = SerialBridge(self.node, self.clock)
        self.bus = bus or FakeEventBus()
        ids = iter(range(1, 10**6))
        self.mapper = EventMapper(lambda: 1_700_000_000_000 + self.clock.t,
                                  lambda: f"e{next(ids)}")
        self.cloud_sent = []
        self.cloud = CloudSync(lambda dev, batch: self.cloud_sent.extend(
            {"device_id": dev, **e} for e in batch), self.clock, downsample_ms=0)
        self.mission = MissionController(ForwardNavigator(), self.clock)
        self.ir = FakeIRReceiver(list(ir))
        cam = FakeCamera(8, 8, self.clock) if camera else None
        self.service = GatewayService(
            bridge=self.bridge, publisher=EventPublisher(self.bus), mapper=self.mapper,
            cloud=self.cloud, mission=self.mission, owner=CommandOwner(self.bridge),
            clock_ms=self.clock, env_sensor=FakeEnvironmentSensor(env, self.clock),
            ir_receiver=self.ir, ir_decoder=IRMissionDecoder(KEYMAP), camera=cam,
            camera_monitor=CameraMonitor(500, self.clock) if camera else None,
            detector=detector, live=live, allow_motion=allow_motion, env_period_ms=1000)

    def run(self, ms, step=50):
        end = self.clock.t + ms
        while self.clock.t < end:
            self.clock.t += step
            self.service.tick()

    def topics(self):
        return [m["topic"] for m in self.bus.messages]

    def last(self, topic):
        return [m["payload"] for m in self.bus.messages if m["topic"] == topic][-1]

    def sent(self, kind):
        return [c for c in self.node.commands if c["type"] == kind]


class PublishingTest(unittest.TestCase):
    def test_node_and_gateway_topics_reach_bus_and_cloud(self):
        r = Rig()
        r.run(1200)
        topics = set(r.topics())
        for t in ("rover/v1/device/heartbeat", "rover/v1/node/distance", "rover/v1/node/motion",
                  "rover/v1/node/light", "rover/v1/node/obstacle", "rover/v1/gateway/environment",
                  "rover/v1/mission/status"):
            self.assertIn(t, topics)
        self.assertTrue(r.last("rover/v1/node/distance")["simulated"])
        devices = {e["device_id"] for e in r.cloud_sent}
        self.assertEqual(devices, {"rover01", "gateway01"})
        keys = {k for e in r.cloud_sent for k in e["values"]}
        self.assertIn("distance_valid", keys)
        self.assertNotIn("valid", keys)

    def test_mission_status_published_only_on_change(self):
        r = Rig()
        r.run(2000)
        states = [m["payload"]["state"] for m in r.bus.messages
                  if m["topic"] == "rover/v1/mission/status"]
        self.assertEqual(states, ["IDLE"])

    def test_bus_failure_never_stops_the_loop(self):
        class Broken(FakeEventBus):
            def publish(self, *a, **k):
                raise OSError("broker gone")
        r = Rig(bus=Broken())
        r.run(500)
        self.assertGreater(r.service.stats["publish_errors"], 0)
        self.assertTrue(r.cloud_sent)  # cloud path still fed


class MissionControlTest(unittest.TestCase):
    def test_ir_select_and_start_run_mission_without_motion_by_default(self):
        r = Rig(ir=[code(0x1), code(0x10)])
        r.run(1500)
        self.assertEqual(r.mission.state, "EXPLORE")
        status = r.last("rover/v1/mission/status")
        self.assertEqual((status["mission_id"], status["state"], status["target_class"]),
                         ("m1", "EXPLORE", "green_circle"))
        self.assertEqual(r.sent("arm") + r.sent("drive"), [])
        ir = r.last("rover/v1/gateway/ir")
        self.assertEqual((ir["event"], ir["simulated"]), ("start", True))

    def test_allow_motion_arms_then_drives_forward_through_the_node_gate(self):
        r = Rig(ir=[code(0x1), code(0x10)], allow_motion=True)
        r.run(1500)
        self.assertEqual(len(r.sent("arm")), 1)
        self.assertTrue(r.sent("drive"))
        self.assertTrue(all(c["action"] == "FORWARD" and c["ttl_ms"] <= 300 for c in r.sent("drive")))
        accepted = [m["payload"] for m in r.bus.messages if m["topic"] == "rover/v1/control/status"
                    and m["payload"]["actual_action"] == "FORWARD"]
        self.assertTrue(accepted)

    def test_ir_stop_sends_stop_immediately_and_latches(self):
        r = Rig(ir=[code(0x1), code(0x10)], allow_motion=True)
        r.run(1000)
        r.ir._codes.append(code(0x11, repeat=True))  # held STOP still stops
        drives_before = len(r.sent("drive"))
        r.run(100)
        self.assertEqual(r.mission.state, "STOPPED")
        self.assertTrue(r.sent("stop"))
        r.run(1000)
        self.assertEqual(len(r.sent("drive")), drives_before)
        self.assertEqual(r.node.gate.action, "STOP")

    def test_operator_stop_reaches_node_even_with_motion_disabled(self):
        r = Rig(ir=[code(0x1), code(0x10)])
        r.run(500)
        r.ir._codes.append(code(0x11))
        r.run(50)
        self.assertEqual(len(r.sent("stop")), 1)
        self.assertEqual(r.sent("arm") + r.sent("drive"), [])

    def test_silent_node_faults_mission_and_reports_link_loss(self):
        r = Rig(ir=[code(0x1), code(0x10)], allow_motion=True)
        r.run(800)
        r.node.emit = False
        r.run(1000)
        self.assertEqual((r.mission.state, r.mission.reason), ("FAULT", "sensor_invalid"))
        self.assertFalse(r.last("rover/v1/device/heartbeat")["connected"])
        self.assertEqual(r.node.gate.action, "STOP")

    def test_missing_camera_faults_a_started_mission(self):
        r = Rig(ir=[code(0x1), code(0x10)], camera=False)
        r.run(500)
        self.assertEqual((r.mission.state, r.mission.reason), ("FAULT", "camera_no_camera"))

    def test_detector_results_published_and_confirm_target(self):
        def detector(frame):
            return (Detection(frame.frame_id, "green_circle", 0.9, (1, 1, 6, 6), 4.0, True),)
        r = Rig(ir=[code(0x1), code(0x10)], detector=detector)
        r.run(1500)
        self.assertEqual(r.mission.state, "FOUND")
        det = r.last("rover/v1/ai/detection")
        self.assertEqual((det["label"], det["bbox_xyxy"], det["valid"]), ("green_circle", [1, 1, 6, 6], True))


class ResilienceTest(unittest.TestCase):
    def test_serial_write_failure_during_operator_stop_does_not_crash_loop(self):
        r = Rig(ir=[code(0x1), code(0x10)], allow_motion=True)
        r.run(500)
        def broken(frame):
            raise OSError("usb unplugged")
        r.node.write = broken
        r.ir._codes.append(code(0x11))
        r.run(200)  # must not raise
        self.assertEqual(r.mission.state, "STOPPED")
        self.assertGreater(sum(r.service.stats["stage_errors"].values()), 0)

    def test_detector_and_sensor_exceptions_are_contained(self):
        def detector(frame):
            raise RuntimeError("model crashed")
        r = Rig(ir=[code(0x1), code(0x10)], detector=detector)
        r.service.env_sensor.read = lambda: (_ for _ in ()).throw(OSError("i2c"))
        r.run(500)
        errors = r.service.stats["stage_errors"]
        self.assertGreater(errors.get("vision", 0), 0)
        self.assertGreater(errors.get("environment", 0), 0)
        self.assertIn("rover/v1/node/distance", r.topics())  # serial path still runs


class LiveModeTest(unittest.TestCase):
    def test_live_mode_refuses_simulated_components(self):
        with self.assertRaisesRegex(ServiceError, "simulated_component_in_live_mode"):
            Rig(live=True)

    def test_live_mode_refuses_motion_flag(self):
        with self.assertRaisesRegex(ServiceError, "motion"):
            Rig(live=True, allow_motion=True)


if __name__ == "__main__":
    unittest.main()
