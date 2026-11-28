"""Mission state machine, forward-only navigator, simulated corridor scenes and
the single command owner. All simulated; nothing here drives a motor."""
import unittest

from gateway.rover_v1.interfaces import Detection, Motion, Observation, Sample
from gateway.rover_v1.mission import (CommandOwner, CorridorScene, ForwardNavigator,
                                      MissionController, MissionError, Sign)
from gateway.rover_v1.serial_bridge import FakeTransport, SerialBridge
from gateway.rover_v1.serial_contract import decode_line, encode

LEVEL = Motion((0.0, 0.0, 9.81), (0.0, 0.0, 0.0), 0.0, 0.0)


def obs(distance=900, obstacle=False, motion=LEVEL, valid=True, t=0):
    if not valid:
        return Observation(Sample(None, False, t, "timeout"), Sample(motion, True, t),
                           Sample(1000, True, t), Sample(obstacle, True, t))
    return Observation(Sample(distance, True, t), Sample(motion, True, t),
                       Sample(1000, True, t), Sample(obstacle, True, t))


def det(frame_id, label="red_triangle", confidence=0.9, valid=True):
    return Detection(frame_id=frame_id, label=label, confidence=confidence,
                     bbox_xyxy=(10, 10, 40, 40), inference_ms=12.0, valid=valid)


class Clock:
    def __init__(self): self.now = 0
    def __call__(self): return self.now


class MissionTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.m = MissionController(ForwardNavigator(clear_mm=350, speed_pct=20), self.clock,
                                   confirm_frames=3, confirm_window_ms=1000, min_confidence=0.7,
                                   search_timeout_ms=60000)

    def step(self, observation=None, detections=(), camera="ok", dt=100):
        self.clock.now += dt
        return self.m.step(observation or obs(), tuple(detections), camera_health=camera)

    def ready(self, target="red_triangle"):
        self.m.select(target)
        self.m.start()

    def test_idle_until_target_and_start(self):
        u = self.step()
        self.assertEqual((u.state, u.intent.action), ("IDLE", "STOP"))
        with self.assertRaises(MissionError):
            self.m.start()  # no target selected
        self.m.select("blue_square")
        self.assertEqual(self.step().state, "READY")
        self.assertEqual(self.step().intent.action, "STOP")

    def test_unknown_target_rejected(self):
        with self.assertRaises(MissionError):
            self.m.select("unknown")

    def test_explore_moves_forward_when_clear(self):
        self.ready()
        u = self.step()
        self.assertEqual((u.state, u.intent.action, u.intent.speed_pct), ("EXPLORE", "FORWARD", 20))

    def test_wall_ahead_blocks_with_stop(self):
        self.ready()
        u = self.step(obs(distance=300))
        self.assertEqual((u.state, u.intent.action, u.reason), ("BLOCKED", "STOP", "no_clear_path"))
        u = self.step(obs(distance=300, obstacle=True))
        self.assertEqual(u.intent.action, "STOP")

    def test_obstacle_blocks(self):
        self.ready()
        self.assertEqual(self.step(obs(obstacle=True)).state, "BLOCKED")

    def test_candidate_stops_before_verifying(self):
        self.ready()
        u = self.step(detections=[det(1)])
        self.assertEqual((u.state, u.intent.action), ("VERIFY", "STOP"))

    def test_confirmation_needs_distinct_frames(self):
        self.ready()
        self.step(detections=[det(1)])
        u = self.step(detections=[det(1)])  # same frame again does not count
        self.assertEqual(u.state, "VERIFY")
        self.step(detections=[det(2)])
        u = self.step(detections=[det(3)])
        self.assertEqual((u.state, u.intent.action), ("FOUND", "STOP"))
        self.assertEqual(self.step(detections=[]).state, "FOUND")  # latched

    def test_low_confidence_or_unknown_never_found(self):
        self.ready()
        for i in range(1, 10):
            u = self.step(detections=[det(i, confidence=0.5), det(100 + i, label="unknown")])
            self.assertNotIn(u.state, ("FOUND", "VERIFY"))
            self.assertEqual(u.intent.action, "FORWARD")

    def test_decoy_never_triggers(self):
        self.ready("red_triangle")
        for i in range(1, 6):
            u = self.step(detections=[det(i, label="blue_square", confidence=0.99)])
            self.assertEqual(u.state, "EXPLORE")

    def test_unconfirmed_candidate_resumes_explore(self):
        self.ready()
        self.step(detections=[det(1)])
        u = self.step(detections=[], dt=1001)
        self.assertEqual((u.state, u.reason), ("EXPLORE", "not_confirmed"))

    def test_stale_confirmations_outside_window_do_not_count(self):
        self.ready()
        self.step(detections=[det(1)])
        self.step(detections=[det(2)], dt=600)
        u = self.step(detections=[det(3)], dt=600)  # frame 1 is now 1200 ms old
        # Three distinct frames arrived, but frame 1 is outside the window, so the
        # target is NOT confirmed; the fixed verify window has also elapsed.
        self.assertNotEqual(u.state, "FOUND")
        self.assertEqual((u.state, u.reason), ("EXPLORE", "not_confirmed"))

    def test_three_frames_inside_window_confirm(self):
        self.ready()
        self.step(detections=[det(1)])
        self.step(detections=[det(2)], dt=400)
        u = self.step(detections=[det(3)], dt=400)  # all within 800 ms
        self.assertEqual(u.state, "FOUND")

    def test_camera_failure_is_safe_hold_fault(self):
        self.ready()
        for health in ("stale", "no_frame", "camera_error"):
            with self.subTest(health=health):
                m = MissionController(ForwardNavigator(), self.clock)
                m.select("red_triangle"); m.start()
                u = m.step(obs(), (), camera_health=health)
                self.assertEqual((u.state, u.intent.action), ("FAULT", "STOP"))

    def test_invalid_critical_sensor_is_fault(self):
        self.ready()
        u = self.step(obs(valid=False))
        self.assertEqual((u.state, u.intent.action, u.reason), ("FAULT", "STOP", "sensor_invalid"))

    def test_fault_and_stop_are_latched_until_reset(self):
        self.ready()
        self.step(obs(valid=False))
        self.assertEqual(self.step().state, "FAULT")
        with self.assertRaises(MissionError):
            self.m.start()
        self.m.reset()
        self.assertEqual(self.step().state, "IDLE")
        self.ready()
        self.m.stop()
        u = self.step()
        self.assertEqual((u.state, u.intent.action), ("STOPPED", "STOP"))
        with self.assertRaises(MissionError):
            self.m.start()  # explicit reset + new start required

    def test_search_timeout_ends_bounded(self):
        m = MissionController(ForwardNavigator(), self.clock, search_timeout_ms=500)
        m.select("red_triangle"); m.start()
        self.clock.now += 400
        self.assertEqual(m.step(obs(), (), camera_health="ok").state, "EXPLORE")
        self.clock.now += 100
        u = m.step(obs(), (), camera_health="ok")
        self.assertEqual((u.state, u.reason, u.intent.action), ("BLOCKED", "search_exhausted", "STOP"))

    def test_navigator_never_turns_or_reverses(self):
        nav = ForwardNavigator()
        for o in (obs(), obs(distance=10), obs(obstacle=True)):
            self.assertIn(nav.decide(o).action, ("FORWARD", "STOP"))


class SceneTests(unittest.TestCase):
    """1-D corridor: rover advances toward an end wall; signs are seen when close."""

    def run_scene(self, target, signs, wall_mm=3000, steps=200, camera_fail_at=None):
        clock = Clock()
        scene = CorridorScene(wall_mm=wall_mm, signs=signs, view_mm=500, mm_per_step=40)
        m = MissionController(ForwardNavigator(clear_mm=350, speed_pct=20), clock,
                              confirm_frames=3, confirm_window_ms=1000, min_confidence=0.7)
        m.select(target); m.start()
        u = None
        for i in range(steps):
            clock.now += 100
            camera = "stale" if camera_fail_at is not None and i >= camera_fail_at else "ok"
            u = m.step(scene.observation(clock.now), scene.detections(clock.now), camera_health=camera)
            scene.apply(u.intent)
            if u.state in ("FOUND", "BLOCKED", "FAULT"):
                break
        return u, scene

    def test_finds_target_and_stops_short_of_it(self):
        u, scene = self.run_scene("red_triangle", [Sign(1500, "red_triangle")])
        self.assertEqual(u.state, "FOUND")
        self.assertLess(scene.position_mm, 1500)
        self.assertTrue(scene.simulated)

    def test_decoys_are_passed_then_target_found(self):
        u, scene = self.run_scene("green_circle", [Sign(800, "blue_square"), Sign(1200, "red_triangle"),
                                                   Sign(2000, "green_circle")])
        self.assertEqual(u.state, "FOUND")
        self.assertGreater(scene.position_mm, 1200)

    def test_only_decoys_ends_blocked_at_wall_without_collision(self):
        u, scene = self.run_scene("green_circle", [Sign(800, "blue_square")], wall_mm=2000)
        self.assertEqual((u.state, u.reason), ("BLOCKED", "no_clear_path"))
        self.assertGreaterEqual(2000 - scene.position_mm, 350 - 40)
        self.assertEqual(scene.collisions, 0)

    def test_camera_loss_during_search_faults(self):
        u, _ = self.run_scene("green_circle", [Sign(2500, "green_circle")], camera_fail_at=5)
        self.assertEqual(u.state, "FAULT")


class CommandOwnerTests(unittest.TestCase):
    """Mission intents become v1 frames only through one owner and the bridge gate."""

    def setUp(self):
        self.clock = Clock()
        self.t = FakeTransport()
        self.bridge = SerialBridge(self.t, self.clock)
        self.owner = CommandOwner(self.bridge, session_prefix="m")

    def node(self, msg):
        self.t.incoming(encode(msg))
        self.bridge.poll()

    def telemetry(self, seq):
        def s(v): return dict(valid=True, sample_ms=seq * 10, value=v, reason=None)
        imu = {**{f"accel_{a}_ms2": 0.0 for a in "xyz"}, **{f"gyro_{a}_rad_s": 0.0 for a in "xyz"},
               "roll_deg": 0.0, "pitch_deg": 0.0}
        self.node(dict(v=1, device_id="rover01", boot_id="b1", seq=seq, uptime_ms=seq * 10,
                       type="telemetry", simulated=True,
                       samples=dict(distance=s(900), motion=s(imu), light=s(1), obstacle=s(False))))

    def sent(self):
        return [decode_line(f.rstrip(b"\n")) for f in self.t.written]

    def ack_arm(self, seq):
        arm = self.sent()[-1]
        self.node(dict(v=1, device_id="rover01", boot_id="b1", seq=seq, uptime_ms=seq * 10,
                       type="status", command_id=arm["command_id"], session_id=arm["session_id"],
                       accepted=True, actual_action="STOP", motor_enabled=False,
                       reason="armed_no_motion"))

    def test_nothing_sent_without_link(self):
        self.owner.apply("FORWARD", 20)
        self.assertEqual(self.t.written, [])

    def test_forward_arms_first_then_drives_after_ack(self):
        self.telemetry(1)
        self.owner.apply("FORWARD", 20)
        self.assertEqual([m["type"] for m in self.sent()], ["arm"])
        self.owner.apply("FORWARD", 20)  # ack not yet received: nothing more
        self.assertEqual(len(self.sent()), 1)
        self.ack_arm(2)
        self.telemetry(3)
        self.owner.apply("FORWARD", 20)
        drive = self.sent()[-1]
        self.assertEqual((drive["type"], drive["action"], drive["observed_seq"]), ("drive", "FORWARD", 3))
        self.assertLessEqual(drive["ttl_ms"], 300)
        self.owner.apply("FORWARD", 20)
        self.assertGreater(self.sent()[-1]["seq"], drive["seq"])

    def test_stop_intent_sends_stop_and_new_session_after(self):
        self.telemetry(1)
        self.owner.apply("FORWARD", 20)
        self.ack_arm(2)
        self.owner.apply("STOP", 0)
        self.assertEqual(self.sent()[-1]["type"], "stop")
        first_session = self.sent()[0]["session_id"]
        self.telemetry(3)
        self.owner.apply("FORWARD", 20)
        rearm = self.sent()[-1]
        self.assertEqual(rearm["type"], "arm")
        self.assertNotEqual(rearm["session_id"], first_session)

    def test_repeated_stop_intent_is_not_spammed(self):
        self.telemetry(1)
        self.owner.apply("STOP", 0)
        self.owner.apply("STOP", 0)
        self.assertEqual([m["type"] for m in self.sent()], ["stop"])

    def test_turns_and_reverse_are_refused(self):
        self.telemetry(1)
        for action in ("LEFT", "RIGHT", "REVERSE"):
            with self.assertRaises(MissionError):
                self.owner.apply(action, 20)
        self.assertEqual(self.t.written, [])


if __name__ == "__main__":
    unittest.main()
