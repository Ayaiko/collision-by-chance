"""Closed-loop regression scenarios: reactive mission + SIMULATED arena.

The planner only receives sensor-equivalent observations; the evaluator uses
ground truth. These results are simulation results, not hardware verification.
"""
import math
import unittest

from gateway.rover_v1.navigation import NavConfig, TurnProfile
from gateway.rover_v1.sim_world import (Box, Fault, Scenario, Thing, Zone, generate, run_episode,
                                        summarize)

SHORT = NavConfig(search_timeout_ms=60000)


def arena(**kw):
    kw.setdefault("start", (500.0, 1500.0, 0.0))
    kw.setdefault("target", "red_triangle")
    return Scenario(seed=kw.pop("seed", 3), name=kw.pop("name", "crafted"), **kw)


class ScenarioTests(unittest.TestCase):
    def test_clear_environment_target_ahead(self):
        r = run_episode(arena(things=[Thing(2500, 1500, "red_triangle", "sign", math.pi)]))
        self.assertEqual((r.state, r.success, r.collisions), ("MISSION_COMPLETE", True, 0))

    def test_bottle_target(self):
        r = run_episode(arena(target="bottle", things=[Thing(2400, 1600, "bottle", "bottle", None, 35)]))
        self.assertTrue(r.success)

    def test_blocked_forward_selects_an_alternative_heading(self):
        sc = arena(width=2600.0, height=2200.0, start=(500.0, 1100.0, 0.0),
                   obstacles=[Box(1000, 1100, 120, 800)],
                   things=[Thing(1500, 250, "blue_square", "sign", math.pi / 2)], target="blue_square")
        r = run_episode(sc)
        self.assertEqual((r.state, r.collisions), ("MISSION_COMPLETE", 0))
        self.assertGreaterEqual(r.scans, 1)

    def test_uncommissioned_turning_is_never_attempted(self):
        sc = arena(obstacles=[Box(1000, 1500, 120, 1400)],
                   things=[Thing(1500, 400, "blue_square", "sign", math.pi / 2)], target="blue_square")
        r = run_episode(sc, turn=TurnProfile(), turn_enabled=False)
        self.assertEqual((r.state, r.reason), ("INCOMPLETE", "forward_blocked_turning_not_commissioned"))
        self.assertEqual((r.collisions, r.node_interventions), (0, 0))

    def test_stuck_in_slip_zone_triggers_recovery(self):
        sc = arena(zones=[Zone(800, 1500, 260, "slip")],
                   things=[Thing(3300, 2600, "green_circle", "sign", math.pi)], target="green_circle")
        r = run_episode(sc, config=SHORT)
        self.assertGreaterEqual(r.recoveries, 1)
        self.assertEqual(r.collisions, 0)

    def test_wrong_targets_never_complete(self):
        for seed in range(4):
            r = run_episode(generate(seed, "wrong_targets_only"), config=SHORT)
            self.assertNotEqual(r.state, "MISSION_COMPLETE", r.scenario)
            self.assertFalse(r.incorrect_completion)

    def test_missing_target_times_out_without_claiming_not_found(self):
        r = run_episode(generate(7, "missing_target"), config=NavConfig(search_timeout_ms=30000))
        self.assertIn(r.state, ("SEARCH_TIMEOUT", "INCOMPLETE"))
        self.assertFalse(r.target_present)

    def test_short_sensor_dropout_is_survived_long_one_faults(self):
        base = dict(things=[Thing(3600, 1500, "red_triangle", "sign", math.pi)])
        short = run_episode(arena(faults=[Fault(2000, 2300, "tof_timeout")], **base))
        self.assertNotEqual(short.state, "FAULT")
        long = run_episode(arena(faults=[Fault(2000, 4000, "tof_timeout")], **base))
        self.assertEqual((long.state, long.reason), ("FAULT", "sensor_invalid:distance"))

    def test_imu_and_camera_and_serial_failures_fault(self):
        base = dict(things=[Thing(3600, 1500, "red_triangle", "sign", math.pi)])
        imu = run_episode(arena(faults=[Fault(2000, 4000, "imu_disconnected")], **base))
        self.assertEqual((imu.state, imu.reason), ("FAULT", "sensor_invalid:motion"))
        cam = run_episode(arena(faults=[Fault(2000, 2600, "camera_error")], **base))
        self.assertEqual((cam.state, cam.reason), ("FAULT", "camera_error"))
        link = run_episode(arena(faults=[Fault(2000, 9000, "comm_stale")], **base))
        self.assertEqual((link.state, link.reason), ("FAULT", "comm_stale"))
        self.assertLess(link.time_ms, 2300)  # immediate, never resumes

    def test_low_light_stops_exploration(self):
        sc = arena(zones=[Zone(500, 1500, 400, "dark")],
                   things=[Thing(2500, 1500, "red_triangle", "sign", math.pi)])
        r = run_episode(sc)
        self.assertEqual((r.state, r.reason), ("INCOMPLETE", "visual_unreliable"))
        self.assertEqual(r.distance_mm, 0)


class BenchmarkRegressionTests(unittest.TestCase):
    """Guards the 30+ seed benchmark (scripts/benchmark-navigation.py). Simulation only."""

    def test_seeded_benchmark_has_no_wrong_completions_and_few_contacts(self):
        from gateway.rover_v1.sim_world import SOLVABLE_KINDS
        results = [run_episode(generate(100 + i, SOLVABLE_KINDS[i % len(SOLVABLE_KINDS)], 3200, 2400))
                   for i in range(32)]
        s = summarize(results)
        self.assertEqual(s["episodes"], 32)
        self.assertEqual(s["incorrect_completion_rate"], 0.0)
        self.assertLessEqual(s["collisions"], 3)
        self.assertGreaterEqual(s["target_discovery_success_rate"], 0.6)
        self.assertTrue(s["simulated"])
        for key in ("mean_completion_time_s", "mean_distance_m", "recoveries", "safety_interventions",
                    "search_timeout_rate"):
            self.assertIn(key, s)


if __name__ == "__main__":
    unittest.main()
