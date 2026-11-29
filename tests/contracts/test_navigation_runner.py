"""Integration through the CLI entry point, using only simulated motion."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from gateway.rover_v1.runner import build
from gateway.rover_v1.service import ServiceError
from gateway.rover_v1.sim_node import SimulatedNodeTransport
from tests.contracts.test_gateway_service import Clock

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

    def test_seeded_communication_loss_stops_and_reports_fault(self):
        args = ("--simulate", "--sim-scenario", "comm_loss", "--sim-seed", "100")
        run = self.cli(*args)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, self.cli(*args).stdout)
        report = json.loads(run.stdout)
        self.assertEqual(report["scenario"], "comm_loss-100")
        self.assertEqual(report["seed"], 100)
        self.assertTrue(report["simulated"])
        self.assertEqual((report["state"], report["reason"], report["time_ms"]),
                         ("FAULT", "comm_stale", 4000))
        self.assertFalse(report["success"])
        self.assertEqual(report["transitions"][-1]["action"], "STOP")

    def test_camera_loss_and_absent_target_are_not_success(self):
        cases = (
            ("camera_error", "FAULT", "camera_error", True),
            ("missing_target", "SEARCH_TIMEOUT", "search_time_exhausted", False),
        )
        for scenario, state, reason, present in cases:
            with self.subTest(scenario=scenario):
                run = self.cli("--simulate", "--sim-scenario", scenario,
                               "--sim-seed", "100", "--sim-target", "red_triangle")
                self.assertEqual(run.returncode, 0, run.stderr)
                report = json.loads(run.stdout)
                self.assertEqual(report["target"], "red_triangle")
                self.assertEqual((report["state"], report["reason"]), (state, reason))
                self.assertEqual(report["target_present"], present)
                self.assertFalse(report["success"])
                self.assertFalse(report["incorrect_completion"])
                self.assertEqual(report["transitions"][-1]["action"], "STOP")

    def test_sim_gateway_accepts_reactive_navigation(self):
        run = self.cli("--simulate", "--sim-gateway", "--reactive", "--no-mqtt", "--no-cloud",
                       "--sim-target", "red_triangle", "--seconds", "0.08")
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["mission_state"], "ARMING")
        self.assertTrue(report["simulated"])
        self.assertFalse(report["motion"])

    def test_reactive_gateway_builder_respects_the_forward_only_node(self):
        clock = Clock()
        node = SimulatedNodeTransport(clock, start_mm=700)
        gateway = build(simulate=True, transport=node, sim_target="green_circle",
                        allow_motion=True, clock=clock, background_cloud=False, reactive=True)

        def advance(seconds):
            clock.t += round(seconds * 1000)

        try:
            gateway.run(seconds=8, clock=clock, sleep=advance)
            self.assertEqual((gateway.service.mission.state, gateway.service.mission.reason),
                             ("INCOMPLETE", "forward_blocked_turning_not_commissioned"))
            self.assertEqual({c["action"] for c in node.commands if c["type"] == "drive"},
                             {"FORWARD"})
            self.assertEqual(node.gate.action, "STOP")
        finally:
            gateway.close()

    def test_sim_gateway_rejects_a_transport_that_could_be_physical(self):
        class LiveTransport:
            simulated = False

        for transport in (LiveTransport(), object()):
            for allow_motion in (False, True):
                with self.subTest(transport=type(transport), allow_motion=allow_motion):
                    with self.assertRaisesRegex(ServiceError, "simulation_requires_simulated_serial_transport"):
                        build(simulate=True, reactive=True, allow_motion=allow_motion,
                              transport=transport)

    def test_seeded_arena_requires_two_dimensional_simulation(self):
        run = self.cli("--simulate", "--sim-gateway", "--sim-scenario", "comm_loss")
        self.assertEqual(run.returncode, 2)
        self.assertIn("2-D", run.stderr)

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
