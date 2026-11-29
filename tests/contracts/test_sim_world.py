"""SIMULATED 2-D arena: sensor-equivalent outputs, faults, node gate, determinism and
planner isolation from ground truth. Not evidence about the physical rover."""
import inspect
import math
import unittest
from pathlib import Path

from gateway.rover_v1 import navigation
from gateway.rover_v1.interfaces import MotionIntent, Observation
from gateway.rover_v1.sim_world import (ROVER_RADIUS_MM, TOF_MAX_MM, Box, Circle, Fault, Scenario,
                                        Thing, World, Zone, generate, run_episode)

FWD = MotionIntent("FORWARD", 20, "t")


def arena(**kw):
    kw.setdefault("start", (500.0, 1500.0, 0.0))
    kw.setdefault("target", "red_triangle")
    return Scenario(seed=kw.pop("seed", 1), name="t", **kw)


class SensorTests(unittest.TestCase):
    def test_tof_measures_from_the_front_and_reports_out_of_range(self):
        w = World(arena(obstacles=[Box(1500, 1500, 100, 2000)]))
        o = w.observation(100)
        self.assertIsInstance(o, Observation)
        expected = 1500 - 50 - 500 - ROVER_RADIUS_MM
        self.assertTrue(o.distance.valid)
        self.assertLess(abs(o.distance.value - expected), 40)
        far = World(arena(width=6000.0, start=(500.0, 1500.0, 0.0)))
        d = far.observation(100).distance
        self.assertEqual((d.valid, d.value, d.reason), (False, None, "out_of_range"))
        self.assertGreater(6000 - 500, TOF_MAX_MM)

    def test_near_obstacle_and_gate(self):
        w = World(arena(obstacles=[Circle(500 + ROVER_RADIUS_MM + 60 + 100, 1500, 100)]))
        o = w.observation(100)
        self.assertTrue(o.obstacle.value)
        self.assertEqual(w.apply(FWD, 100, 100), "refused_unsafe")
        self.assertEqual(w.node_interventions, 1)

    def test_contact_is_counted_and_produces_an_imu_jolt(self):
        w = World(arena(obstacles=[Circle(800, 1500, 100)]), stop_mm=-1)
        w._last_tof, w._last_ky = 1000, False  # bypass the simulated gate to force a contact
        for t in range(100, 3000, 100):
            w._last_tof, w._last_ky = 1000, False
            if w.apply(FWD, 100, t) == "collision":
                break
        self.assertEqual(w.collisions, 1)
        ax = w.observation(t + 100).motion.value.accel_ms2[0]
        self.assertLess(ax, -4.0)

    def test_rotation_reports_gyro_and_turn_gate(self):
        w = World(arena())
        w.observation(100)
        w.apply(MotionIntent("LEFT", 25, "t"), 100, 100)
        self.assertGreater(w.observation(200).motion.value.gyro_rad_s[2], 0.5)
        locked = World(arena(), turn_enabled=False)
        locked.observation(100)
        self.assertEqual(locked.apply(MotionIntent("LEFT", 25, "t"), 100, 100), "refused_turn")
        self.assertEqual(locked.apply(MotionIntent("REVERSE", 20, "t"), 100, 100), "refused_action")


class CameraTests(unittest.TestCase):
    def seen(self, scenario, frames=20):
        w = World(scenario)
        labels = set()
        for t in range(100, 100 * (frames + 1), 100):
            dets, frame_ms, health = w.camera(t)
            labels |= {d.label for d in dets}
        return labels, health

    def test_target_in_view_is_detected(self):
        labels, health = self.seen(arena(things=[Thing(1500, 1500, "red_triangle", "sign", math.pi)]))
        self.assertIn("red_triangle", labels)
        self.assertEqual(health, "ok")

    def test_occluded_or_facing_away_or_dark_is_not(self):
        occluded = arena(things=[Thing(1800, 1500, "red_triangle", "sign", math.pi)],
                         obstacles=[Box(1200, 1500, 80, 400)])
        self.assertNotIn("red_triangle", self.seen(occluded)[0])
        away = arena(things=[Thing(1500, 1500, "red_triangle", "sign", 0.0)])
        self.assertNotIn("red_triangle", self.seen(away)[0])
        dark = arena(things=[Thing(1500, 1500, "red_triangle", "sign", math.pi)],
                     zones=[Zone(500, 1500, 300, "dark")])
        labels, health = self.seen(dark)
        self.assertEqual((labels, health), (set(), "low_light"))

    def test_faults_use_contract_reasons(self):
        w = World(arena(faults=[Fault(0, 1000, "tof_timeout"), Fault(1000, 2000, "comm_stale"),
                                Fault(2000, 3000, "imu_disconnected"), Fault(3000, 4000, "camera_error")]))
        self.assertEqual(w.observation(500).distance.reason, "timeout")
        self.assertEqual(w.observation(1500).motion.reason, "stale")
        self.assertEqual(w.observation(2500).motion.reason, "disconnected")
        self.assertEqual(w.camera(3500)[2], "camera_error")


class IsolationAndDeterminismTests(unittest.TestCase):
    def test_same_seed_same_world_and_outcome(self):
        a, b = generate(11, "random"), generate(11, "random")
        self.assertEqual((a.start, a.obstacles, a.things), (b.start, b.obstacles, b.things))
        ra, rb = run_episode(a, max_ms=30000), run_episode(b, max_ms=30000)
        self.assertEqual((ra.state, ra.time_ms, ra.path), (rb.state, rb.time_ms, rb.path))

    def test_planner_never_sees_ground_truth(self):
        src = Path(inspect.getsourcefile(navigation)).read_text(encoding="utf-8")
        self.assertNotIn("sim_world", src)
        params = set(inspect.signature(navigation.ReactiveNavigationMission.step).parameters)
        self.assertEqual(params, {"self", "observation", "detections", "camera_health",
                                  "frame_ms", "observation_ms"})

    def test_generated_scenarios_are_labelled_and_varied(self):
        kinds = ("random", "narrow_passage", "enclosure", "distractors", "occluded", "dynamic",
                 "slip", "dark_patch", "missing_target", "wrong_targets_only", "comm_loss")
        for i, kind in enumerate(kinds):
            sc = generate(200 + i, kind)
            self.assertTrue(sc.simulated)
            self.assertFalse(World(sc)._overlaps(*sc.start[:2], 0), kind)
        self.assertTrue(any(isinstance(o, Box) and o.angle not in (0.0,) for o in generate(5).obstacles))
        self.assertFalse(any(t.label == generate(3, "missing_target").target
                             for t in generate(3, "missing_target").things))


if __name__ == "__main__":
    unittest.main()
