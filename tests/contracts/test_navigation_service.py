"""ReactiveNavigationMission inside GatewayService with the SIMULATED node (serial path).

The v1 serial gate is forward-only: whatever the planner wants, only arm/drive
FORWARD/stop reach the node; turn intents become STOP. Simulation only."""
import unittest

from gateway.rover_v1.navigation import NavConfig, ReactiveNavigationMission, TurnProfile
from gateway.rover_v1.interfaces import IRCode
from gateway.rover_v1.pi_adapters import IRMissionDecoder, load_keymap

from tests.contracts.test_gateway_service import Rig, code

SIM_TURNS = TurnProfile(commissioned=True, record_id="SIMULATED-test", simulated=True)


def nav_rig(turn, **kw):
    r = Rig(allow_motion=True, ir=[code(0x2), code(0x10)], **kw)
    r.mission = ReactiveNavigationMission(r.clock, NavConfig(), turn=turn)
    r.service.mission = r.mission
    return r


class NavigationServiceTest(unittest.TestCase):
    def test_drives_forward_then_stops_and_reports_incomplete_without_turning(self):
        r = nav_rig(TurnProfile(), node_kw={"start_mm": 1200})
        r.run(12000)
        drives = r.sent("drive")
        self.assertTrue(drives)
        self.assertEqual({d["action"] for d in drives}, {"FORWARD"})
        self.assertEqual((r.mission.state, r.mission.reason),
                         ("INCOMPLETE", "forward_blocked_turning_not_commissioned"))
        self.assertGreater(r.node.distance_mm(), NavConfig().stop_mm)
        states = {m["payload"]["state"] for m in r.bus.messages if m["topic"] == "rover/v1/mission/status"}
        self.assertTrue({"ARMING", "MOVING", "INCOMPLETE"} <= states)
        self.assertTrue(r.sent("stop"))

    def test_turn_intents_never_reach_the_node(self):
        r = nav_rig(SIM_TURNS, node_kw={"start_mm": 900})
        actions = []
        for _ in range(200):
            r.run(50)
            actions.append(r.mission.state)
        self.assertIn("SCANNING", actions)
        self.assertEqual({d["action"] for d in r.sent("drive")}, {"FORWARD"})

    def test_forward_lease_is_not_renewed_after_a_slow_vision_tick(self):
        r = nav_rig(TurnProfile(), node_kw={"start_mm": 1200})
        r.run(800)
        self.assertEqual(r.node.gate.action, "FORWARD")
        drives = len(r.sent("drive"))

        def slow_detector(frame):
            r.clock.t += 350
            return ()

        r.service.detector = slow_detector
        r.service.tick()
        self.assertEqual((r.mission.state, r.mission.reason), ("FAULT", "comm_stale"))
        self.assertEqual(len(r.sent("drive")), drives)
        self.assertEqual(r.node.gate.action, "STOP")

    def test_inference_failure_stops_the_moving_rover(self):
        r = nav_rig(TurnProfile(), node_kw={"start_mm": 1200})
        r.run(800)
        self.assertEqual(r.node.gate.action, "FORWARD")
        drives = len(r.sent("drive"))

        def broken_detector(frame):
            raise RuntimeError("detector failed")

        r.service.detector = broken_detector
        r.service.tick()
        self.assertEqual((r.mission.state, r.mission.reason), ("FAULT", "camera_vision_error"))
        self.assertEqual(len(r.sent("drive")), drives)
        self.assertEqual(r.node.gate.action, "STOP")

    def test_ir_keymap_may_select_bottle(self):
        keymap = load_keymap({"protocol": "NEC", "address": 0, "keys": {
            "0x1": "select_green_circle", "0x2": "select_red_triangle", "0x3": "select_blue_square",
            "0x4": "select_bottle", "0x10": "start", "0x11": "stop"}})
        event = IRMissionDecoder(keymap).decode(IRCode("NEC", 0, 0x4, False))
        self.assertEqual(event, {"event": "select", "target_class": "bottle"})


if __name__ == "__main__":
    unittest.main()
