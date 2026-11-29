"""Reactive navigation (IF-12/IF-13 v1b): scoring, history, yaw, and the explicit
state machine. Hardware independent: fake clock, scripted observations and a
tiny simulated turntable. Nothing here drives a motor."""
import math
import random
import unittest

from gateway.rover_v1.interfaces import Detection, Motion, Observation, Sample
from gateway.rover_v1.navigation import (NAV_STATES, TARGETS, ActionHistory, DirectionScorer,
                                         HeadingReading, NavConfig, NavigationError,
                                         ReactiveNavigationMission, TurnProfile, YawTracker)

COMMISSIONED = TurnProfile(commissioned=True, record_id="sim-commissioning", simulated=True)


class Clock:
    def __init__(self):
        self.now = 1000

    def __call__(self):
        return self.now


def obs(t, distance=900, obstacle=False, gz=0.0, roll=0.0, light=1500, dreason=None,
        motion_valid=True, obstacle_valid=True, comm=None):
    if comm:
        bad = Sample(None, False, t, comm)
        return Observation(bad, bad, bad, bad)
    d = Sample(None, False, t, dreason) if dreason else Sample(distance, True, t)
    m = (Sample(Motion((0.0, 0.0, 9.81), (0.0, 0.0, gz), roll, 0.0), True, t) if motion_valid
         else Sample(None, False, t, "disconnected"))
    o = Sample(obstacle, True, t) if obstacle_valid else Sample(None, False, t, "invalid")
    return Observation(d, m, Sample(light, True, t), o)


def det(frame_id, label="red_triangle", confidence=0.9):
    return Detection(frame_id=frame_id, label=label, confidence=confidence,
                     bbox_xyxy=(10, 10, 40, 40), inference_ms=5.0, valid=True)


class Turntable:
    """SIMULATED: in-place rotation only. distance_fn(yaw_deg) -> mm or None."""
    simulated = True

    def __init__(self, distance_fn, rate_deg_s_per_pct=3.0, obstacle_fn=None):
        self.yaw, self.fn, self.rate = 0.0, distance_fn, rate_deg_s_per_pct
        self.obstacle_fn = obstacle_fn
        self.gz = 0.0
        self.forward_ms = 0

    def observation(self, t, **kw):
        if self.obstacle_fn is not None:
            kw["obstacle"] = self.obstacle_fn(self.yaw)
        d = self.fn(self.yaw)
        if d is None:
            return obs(t, dreason="out_of_range", gz=self.gz, **kw)
        return obs(t, distance=d, gz=self.gz, **kw)

    def apply(self, intent, dt_ms):
        sign = {"LEFT": 1, "RIGHT": -1}.get(intent.action, 0)
        rate = sign * self.rate * intent.speed_pct
        self.yaw += rate * dt_ms / 1000.0
        self.gz = math.radians(rate)
        if intent.action == "FORWARD":
            self.forward_ms += dt_ms


def reading(rel, d, valid=True, reason=None, blocked=False):
    return HeadingReading(rel_deg=rel, distance_mm=d if valid else None, valid=valid,
                          reason=reason, blocked=blocked)


# ------------------------------------------------------------------ scoring
class ScorerTests(unittest.TestCase):
    def scorer(self, **weights):
        cfg = NavConfig(random_weight=0.0, **weights)
        return DirectionScorer(cfg, random.Random(1))

    def test_prefers_more_clearance_at_equal_turn(self):
        best, _ = self.scorer().select([reading(45, 800), reading(-45, 1600)], ActionHistory(), 0.0)
        self.assertEqual(best.rel_deg, -45)

    def test_turn_effort_breaks_clearance_ties(self):
        best, _ = self.scorer().select([reading(135, 1500), reading(45, 1500)], ActionHistory(), 0.0)
        self.assertEqual(best.rel_deg, 45)

    def test_recent_heading_is_penalised(self):
        history = ActionHistory()
        for _ in range(3):
            history.record(90.0)
        best, scores = self.scorer().select([reading(90, 1500), reading(-90, 1400)], history, 0.0)
        self.assertEqual(best.rel_deg, -90)
        self.assertLess(scores[90], scores[-90])

    def test_unknown_and_short_headings_are_inadmissible(self):
        s = self.scorer()
        best, scores = s.select([reading(0, None, valid=False, reason="out_of_range"),
                                 reading(45, 300), reading(-45, 400)], ActionHistory(), 0.0)
        self.assertIsNone(best)
        self.assertEqual(set(scores.values()), {None})

    def test_at_sensor_limit_is_uncertain_and_scores_lower_than_a_measured_one(self):
        s = self.scorer(clearance_cap_mm=1500)
        far = s.score(reading(30, NavConfig().sensor_max_mm), 0.0, ActionHistory(), 0.0)
        measured = s.score(reading(30, 1500), 0.0, ActionHistory(), 0.0)
        self.assertLess(far, measured)

    def test_safety_flag_overrides_any_weight(self):
        s = self.scorer(clearance_weight=100.0)
        self.assertIsNone(s.score(reading(0, 2000, blocked=True), 0.0, ActionHistory(), 0.0))

    def test_randomness_is_bounded_and_seeded(self):
        cfg = NavConfig(random_weight=0.2)
        a = DirectionScorer(cfg, random.Random(7)).score(reading(0, 1000), 0, ActionHistory(), 0)
        b = DirectionScorer(cfg, random.Random(7)).score(reading(0, 1000), 0, ActionHistory(), 0)
        base = self.scorer().score(reading(0, 1000), 0, ActionHistory(), 0)
        self.assertEqual(a, b)
        self.assertLessEqual(abs(a - base), 0.2 + 1e-9)


class HistoryAndYawTests(unittest.TestCase):
    def test_oscillation_detected(self):
        h = ActionHistory()
        for heading in (90, -90, 90, -90, 90, -90):
            h.record(heading)
        self.assertTrue(h.oscillating())
        h2 = ActionHistory()
        for heading in (0, 45, 90, 135, 180, 225):
            h2.record(heading)
        self.assertFalse(h2.oscillating())

    def test_yaw_integrates_node_sample_deltas_only(self):
        y = YawTracker(gyro_sign=1)
        y.update(Sample(Motion((0, 0, 9.81), (0, 0, math.radians(90)), 0, 0), True, 1000))
        y.update(Sample(Motion((0, 0, 9.81), (0, 0, math.radians(90)), 0, 0), True, 1500))
        self.assertAlmostEqual(y.yaw_deg, 45.0, places=6)
        y.update(Sample(Motion((0, 0, 9.81), (0, 0, math.radians(90)), 0, 0), True, 1500))  # repeat
        y.update(Sample(Motion((0, 0, 9.81), (0, 0, math.radians(90)), 0, 0), True, 1400))  # old
        self.assertAlmostEqual(y.yaw_deg, 45.0, places=6)
        mirrored = YawTracker(gyro_sign=-1)
        mirrored.update(Sample(Motion((0, 0, 9.81), (0, 0, 1.0), 0, 0), True, 0))
        mirrored.update(Sample(Motion((0, 0, 9.81), (0, 0, 1.0), 0, 0), True, 100))
        self.assertLess(mirrored.yaw_deg, 0)

    def test_commissioned_profile_needs_a_record(self):
        with self.assertRaises(ValueError):
            TurnProfile(commissioned=True)

    def test_live_mission_refuses_simulated_turn_profile(self):
        with self.assertRaises(NavigationError):
            ReactiveNavigationMission(Clock(), turn=COMMISSIONED, live=True)


# ------------------------------------------------------------ state machine
class MissionTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()

    def mission(self, turn=TurnProfile(), **cfg):
        return ReactiveNavigationMission(self.clock, NavConfig(**cfg), turn=turn, rng=random.Random(3))

    def step(self, m, o=None, dets=(), camera="ok", dt=100, frame_age=0):
        self.clock.now += dt
        return m.step(o or obs(self.clock.now), tuple(dets), camera,
                      frame_ms=self.clock.now - frame_age, observation_ms=self.clock.now)

    def started(self, target="red_triangle", **kw):
        m = self.mission(**kw)
        m.select(target)
        m.start()
        return m

    def run_to_exploring(self, m, **o):
        for _ in range(10):
            u = self.step(m, obs(self.clock.now + 100, **o))
            if u.state != "ARMING":
                return u
        self.fail("stuck in ARMING")

    def test_states_are_explicit_and_never_claim_not_found(self):
        self.assertEqual(set(NAV_STATES), {
            "IDLE", "ARMING", "EXPLORING", "SCANNING", "SELECTING_DIRECTION", "TURNING", "MOVING",
            "OBSTACLE_STOP", "RECOVERY", "TARGET_VERIFY", "MISSION_COMPLETE", "SEARCH_TIMEOUT",
            "INCOMPLETE", "FAULT", "EMERGENCY_STOP"})
        self.assertIn("bottle", TARGETS)

    def test_idle_and_selection(self):
        m = self.mission()
        self.assertEqual((self.step(m).state, self.step(m).intent.action), ("IDLE", "STOP"))
        with self.assertRaises(NavigationError):
            m.start()
        with self.assertRaises(NavigationError):
            m.select("unknown")
        m.select("bottle")
        self.assertEqual(m.target, "bottle")

    def test_arming_settles_without_motion_then_moves_forward(self):
        m = self.started()
        u = self.step(m)
        self.assertEqual((u.state, u.intent.action), ("ARMING", "STOP"))
        u = self.run_to_exploring(m)
        for _ in range(3):
            if u.state == "MOVING":
                break
            u = self.step(m)
        self.assertEqual((u.state, u.intent.action, u.intent.speed_pct), ("MOVING", "FORWARD", 20))

    def test_stops_before_obstacle_and_is_incomplete_without_turn_commissioning(self):
        m = self.started()
        self.run_to_exploring(m)
        self.step(m)
        u = self.step(m, obs(self.clock.now + 100, distance=420))
        self.assertEqual((u.state, u.intent.action), ("OBSTACLE_STOP", "STOP"))
        actions = set()
        for _ in range(30):
            u = self.step(m, obs(self.clock.now + 100, distance=420))
            actions.add(u.intent.action)
        self.assertEqual(u.state, "INCOMPLETE")
        self.assertEqual(u.reason, "forward_blocked_turning_not_commissioned")
        self.assertEqual(actions, {"STOP"})

    def test_out_of_range_is_no_evidence_not_a_fault(self):
        m = self.started()
        self.run_to_exploring(m, dreason="out_of_range")
        u = self.step(m, obs(self.clock.now + 100, dreason="out_of_range"))
        self.assertNotIn(u.state, ("FAULT", "MOVING"))
        self.assertEqual(u.intent.action, "STOP")

    def drive(self, m, table, ticks, **kw):
        out, self.yaws = [], []
        for _ in range(ticks):
            self.clock.now += 100
            u = m.step(table.observation(self.clock.now, **kw), (), "ok",
                       frame_ms=self.clock.now, observation_ms=self.clock.now)
            table.apply(u.intent, 100)
            out.append(u)
            self.yaws.append(table.yaw)
            if u.state in ("MISSION_COMPLETE", "SEARCH_TIMEOUT", "INCOMPLETE", "FAULT",
                           "EMERGENCY_STOP"):
                break
        return out

    def test_blocked_forward_scans_and_selects_the_open_side(self):
        # Wall ahead (400 mm), open sector to the right (-120..-40), short on the left.
        def distance(yaw):
            yaw = (yaw + 180) % 360 - 180
            return 1600 if -120 < yaw < -40 else (500 if yaw > 30 else 400)
        table = Turntable(distance)
        m = self.started(turn=COMMISSIONED)
        trace = self.drive(m, table, 200)
        states = [u.state for u in trace]
        for s in ("SCANNING", "SELECTING_DIRECTION", "TURNING", "MOVING"):
            self.assertIn(s, states)
        self.assertNotIn("REVERSE", {u.intent.action for u in trace})
        chosen = [d.chosen_rel_deg for d in m.decisions if d.chosen_rel_deg is not None]
        self.assertTrue(chosen and chosen[0] in (-50, -75), chosen)
        moving_yaw = [y for u, y in zip(trace, self.yaws) if u.state == "MOVING"]
        self.assertTrue(moving_yaw)
        self.assertLess(abs(((moving_yaw[0] + 180) % 360 - 180) - chosen[0]), 10)

    def test_turning_rejected_when_near_obstacle_flag_set(self):
        table = Turntable(lambda yaw: 400)
        m = self.started(turn=COMMISSIONED)
        trace = self.drive(m, table, 80, obstacle=True)
        self.assertFalse({"LEFT", "RIGHT", "FORWARD"} & {u.intent.action for u in trace})
        self.assertGreaterEqual(m.safety_interventions, 1)

    def test_near_obstacle_during_scan_rotation_only_retreats_the_swept_arc(self):
        table = Turntable(lambda yaw: 400, obstacle_fn=lambda yaw: yaw > 20)
        m = self.started(turn=COMMISSIONED)
        trace = self.drive(m, table, 300)
        flagged = [i for i, y in enumerate(self.yaws) if y > 20]
        self.assertTrue(flagged, "rotation never reached the obstacle")
        first = flagged[0]
        # While KY-032 keeps reporting the obstacle, no rotation of any kind is commanded
        # (not even the retreat): the rover holds, then ends INCOMPLETE.
        after = [u.intent.action for u in trace[first + 1:] if u.intent.action != "STOP"]
        self.assertEqual(after, [])
        self.assertIn("turn_blocked_retreat", [u.reason for u in trace])
        self.assertEqual(trace[-1].state, "INCOMPLETE")
        self.assertLessEqual(max(self.yaws), 20 + 2 * 7.5 + 1e-9)  # at most one tick past the flag
        self.assertGreaterEqual(m.safety_interventions, 1)

    def blocked_mid_rotation(self):
        """Rotate left into a KY-032 hit at yaw > 20 -> RECOVERY with a retreat target."""
        table = Turntable(lambda yaw: 400, obstacle_fn=lambda yaw: yaw > 20)
        m = self.started(turn=COMMISSIONED)
        for _ in range(100):
            self.drive(m, table, 1)
            if m.state == "RECOVERY" and m._retreat_target is not None:
                return m, table
        self.fail("never entered retreat")

    def test_retreat_stops_if_the_arc_or_front_becomes_unsafe(self):  # review finding 1
        m, table = self.blocked_mid_rotation()
        table.obstacle_fn, table.fn = (lambda yaw: True), (lambda yaw: 50)
        trace = self.drive(m, table, 40)
        self.assertFalse({"LEFT", "RIGHT", "FORWARD"} & {u.intent.action for u in trace})

    def test_retreat_target_dies_when_recovery_is_left(self):  # review finding 2
        m, table = self.blocked_mid_rotation()
        self.clock.now += 100
        m.step(obs(self.clock.now, dreason="timeout"), (), "ok", frame_ms=self.clock.now,
               observation_ms=self.clock.now)
        self.assertEqual(m.state, "OBSTACLE_STOP")
        self.assertIsNone(m._retreat_target)

    def test_node_clock_going_backwards_faults(self):  # review finding 3 (node reboot)
        m = self.started()
        self.run_to_exploring(m)
        self.step(m, obs(self.clock.now + 100))
        u = self.step(m, obs(5))
        self.assertEqual((u.state, u.reason, u.intent.action), ("FAULT", "imu_time_reversed", "STOP"))

    def test_reset_forgets_the_target(self):  # review finding 9
        m = self.started()
        m.stop()
        m.reset()
        with self.assertRaises(NavigationError):
            m.start()

    def test_uncommissioned_profile_never_produces_a_rotation_intent(self):
        m = self.started()
        m._frame_yaw = 0.0
        m._start_rotation(90, self.clock.now)
        self.assertIsNone(m._rotate(90, self.clock.now))  # defence in depth below the scan plan

    def test_forward_range_jump_while_driving_stops(self):
        m = self.started()
        self.run_to_exploring(m)
        for d in (1100, 1000, 900):
            u = self.step(m, obs(self.clock.now + 100, distance=d))
        self.assertEqual(u.state, "MOVING")
        u = self.step(m, obs(self.clock.now + 100, distance=1400))
        self.assertEqual((u.state, u.reason, u.intent.action), ("OBSTACLE_STOP", "cone_exit", "STOP"))

    def test_turning_rejected_when_front_inside_swept_margin(self):
        table = Turntable(lambda yaw: 60)  # inside COMMISSIONED.min_front_mm
        m = self.started(turn=COMMISSIONED)
        trace = self.drive(m, table, 80)
        self.assertFalse({"LEFT", "RIGHT", "FORWARD"} & {u.intent.action for u in trace})

    def test_no_admissible_heading_recovers_then_incomplete(self):
        table = Turntable(lambda yaw: 400)  # enclosed: nothing clear in any direction
        m = self.started(turn=COMMISSIONED)
        trace = self.drive(m, table, 2000)
        states = [u.state for u in trace]
        self.assertIn("RECOVERY", states)
        self.assertEqual(trace[-1].state, "INCOMPLETE")
        self.assertEqual(trace[-1].reason, "no_admissible_direction")
        self.assertGreaterEqual(m.recoveries, NavConfig().max_recoveries)
        self.assertNotIn("FORWARD", {u.intent.action for u in trace})

    def test_stuck_forward_progress_triggers_recovery(self):
        table = Turntable(lambda yaw: 900)  # distance never decreases while driving
        m = self.started(turn=COMMISSIONED)
        trace = self.drive(m, table, 60)
        self.assertIn("RECOVERY", [u.state for u in trace])
        self.assertIn("stuck", [d.reason for d in m.decisions])

    def test_verify_requires_distinct_fresh_frames(self):
        m = self.started()
        self.run_to_exploring(m)
        u = self.step(m, dets=[det(1)])
        self.assertEqual((u.state, u.intent.action), ("TARGET_VERIFY", "STOP"))
        u = self.step(m, dets=[det(1)])  # same frame again does not count
        u = self.step(m, dets=[det(2)])
        self.assertEqual(u.state, "TARGET_VERIFY")
        u = self.step(m, dets=[det(3)])
        self.assertEqual((u.state, u.intent.action), ("MISSION_COMPLETE", "STOP"))
        self.assertEqual(m.confirmed_frames, (1, 2, 3))
        self.assertEqual(self.step(m).state, "MISSION_COMPLETE")  # latched

    def test_wrong_and_weak_detections_never_complete(self):
        m = self.started()
        self.run_to_exploring(m)
        for i in range(30):
            u = self.step(m, dets=[det(i, label="blue_square"), det(1000 + i, confidence=0.3)])
            self.assertNotEqual(u.state, "MISSION_COMPLETE")
            self.assertNotEqual(u.state, "TARGET_VERIFY")

    def test_unconfirmed_candidate_resumes_search_with_cooldown(self):
        m = self.started(verify_timeout_ms=500)
        self.run_to_exploring(m)
        self.assertEqual(self.step(m, dets=[det(1)]).state, "TARGET_VERIFY")
        for _ in range(6):
            u = self.step(m)
        self.assertNotEqual(u.state, "TARGET_VERIFY")
        self.assertEqual(m.rejected_candidates, 1)
        u = self.step(m, dets=[det(2)])  # cooldown: not re-verified immediately
        self.assertNotEqual(u.state, "TARGET_VERIFY")

    def test_stale_frame_and_camera_error_fault(self):
        m = self.started()
        self.run_to_exploring(m)
        u = self.step(m, frame_age=2000)
        self.assertEqual((u.state, u.reason), ("FAULT", "camera_stale"))
        m2 = self.started()
        self.run_to_exploring(m2)
        self.assertEqual(self.step(m2, camera="camera_error").state, "FAULT")

    def test_comm_loss_faults_immediately_and_never_resumes(self):
        m = self.started()
        self.run_to_exploring(m)
        u = self.step(m, obs(self.clock.now + 100, comm="stale"))
        self.assertEqual((u.state, u.intent.action), ("FAULT", "STOP"))
        for _ in range(5):
            self.assertEqual(self.step(m).state, "FAULT")

    def test_transient_sensor_dropout_holds_then_persistent_faults(self):
        m = self.started(sensor_grace_ms=400)
        self.run_to_exploring(m)
        u = self.step(m, obs(self.clock.now + 100, dreason="timeout"))
        self.assertEqual(u.intent.action, "STOP")
        self.assertNotEqual(u.state, "FAULT")
        self.assertNotEqual(self.step(m).state, "FAULT")
        for _ in range(6):
            u = self.step(m, obs(self.clock.now + 100, motion_valid=False))
        self.assertEqual((u.state, u.reason), ("FAULT", "sensor_invalid:motion"))

    def test_tilt_and_operator_stop_are_latched_emergency_stops(self):
        m = self.started()
        self.run_to_exploring(m)
        u = self.step(m, obs(self.clock.now + 100, roll=30.0))
        self.assertEqual((u.state, u.reason), ("EMERGENCY_STOP", "tilt_exceeded"))
        m2 = self.started()
        self.run_to_exploring(m2)
        m2.stop()
        for _ in range(3):
            self.assertEqual(self.step(m2).state, "EMERGENCY_STOP")
        m2.reset()
        self.assertEqual(m2.state, "IDLE")

    def test_search_timeout(self):
        m = self.started(search_timeout_ms=1000)
        self.run_to_exploring(m)
        for _ in range(12):
            u = self.step(m)
        self.assertEqual((u.state, u.intent.action), ("SEARCH_TIMEOUT", "STOP"))

    def test_unreliable_vision_holds_then_incomplete(self):
        m = self.started(low_light_hold_ms=500)
        self.run_to_exploring(m)
        u = self.step(m, camera="low_light")
        self.assertEqual(u.intent.action, "STOP")
        for _ in range(6):
            u = self.step(m, camera="low_light")
        self.assertEqual((u.state, u.reason), ("INCOMPLETE", "visual_unreliable"))

    def test_dark_light_sample_slows_the_rover(self):
        m = self.started()
        self.run_to_exploring(m, light=3900)
        u = self.step(m, obs(self.clock.now + 100, light=3900))
        u = self.step(m, obs(self.clock.now + 100, light=3900))
        self.assertEqual(u.intent.action, "FORWARD")
        self.assertEqual(u.intent.speed_pct, NavConfig().slow_speed_pct)


if __name__ == "__main__":
    unittest.main()
