"""Integration through the CLI entry point, using only simulated motion."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class NavigationRunnerTests(unittest.TestCase):
    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "scripts/run-gateway-v1.py", *args],
            cwd=ROOT, capture_output=True, text=True, timeout=15, check=False,
        )

    def test_simulate_avoids_obstacle_and_confirms_the_target(self):
        run = self.cli("--simulate")
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertTrue(report["simulated"])
        self.assertEqual(report["target"], "blue_square")
        self.assertEqual(report["state"], "MISSION_COMPLETE")
        self.assertTrue(report["success"])
        self.assertFalse(report["incorrect_completion"])
        self.assertEqual(report["collisions"], 0)
        states = [entry["state"] for entry in report["transitions"]]
        expected = ["OBSTACLE_STOP", "SCANNING", "SELECTING_DIRECTION", "TURNING",
                    "MOVING", "TARGET_VERIFY", "MISSION_COMPLETE"]
        cursor = iter(states)
        for state in expected:
            self.assertIn(state, cursor, states)
        first_stop = next(entry for entry in report["transitions"] if entry["state"] == "OBSTACLE_STOP")
        self.assertEqual(first_stop["position_mm"], report["arena"]["start_mm"])
        self.assertEqual(first_stop["action"], "STOP")
        self.assertGreater(first_stop["front_mm"], 0)
        self.assertLess(first_stop["front_mm"], 450)
        self.assertEqual(report["transitions"][-1]["action"], "STOP")
        obstacle = report["arena"]["obstacle"]
        self.assertGreater(report["transitions"][-1]["position_mm"][0], obstacle["x"] + obstacle["w"] / 2)

    def test_legacy_gateway_simulation_is_still_available(self):
        run = self.cli("--simulate", "--sim-gateway", "--no-mqtt", "--no-cloud",
                       "--seconds", "0.01")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["mission_state"], "IDLE")

    def test_target_and_short_time_limit_use_simulated_time(self):
        run = self.cli("--simulate", "--sim-target", "bottle", "--seconds", "0.2")
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual((report["target"], report["time_ms"], report["success"]),
                         ("bottle", 200, False))
        self.assertEqual(report["termination"], "time_limit")


    def test_old_gateway_arm_flag_keeps_the_existing_simulated_route(self):
        run = self.cli("--simulate", "--no-mqtt", "--no-cloud", "--allow-motion",
                       "--sim-target", "green_circle", "--seconds", "0.01")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("mission_state", json.loads(run.stdout))

    def test_only_simulate_accepts_gateway_simulation_flag(self):
        run = self.cli("--sim-gateway")
        self.assertEqual(run.returncode, 2)
        self.assertIn("require --simulate", run.stderr)
