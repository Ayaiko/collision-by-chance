import unittest

from model import Rejected, Rover


class RoverTests(unittest.TestCase):
    def setUp(self):
        self.rover = Rover(0)

    def step(self, first, last, lease=None, direction=None):
        for tick in range(first, last + 1):
            now = tick / 100
            if lease and tick % 10 == 0 and self.rover.lease == lease:
                self.rover.pulse(lease, tick, direction, now)
            self.rover.advance(now)

    def test_arm_does_not_move_without_heartbeat(self):
        self.rover.arm("AUTO", 0)
        self.step(1, 35)
        self.assertEqual(self.rover.x, 0.85)
        self.assertEqual(self.rover.reason, "link_timeout")

    def test_manual_advance_and_release(self):
        lease = self.rover.arm("MANUAL", 0)
        self.step(1, 70, lease, "forward")
        self.assertGreater(self.rover.x, 1.15)
        x = self.rover.x
        self.rover.pulse(lease, 71, None, 0.71)
        self.step(71, 90, lease)
        self.assertEqual(self.rover.x, x)
        self.assertEqual(self.rover.motion, "idle")

    def test_release_rejects_out_of_order_direction(self):
        lease = self.rover.arm("MANUAL", 0)
        self.rover.pulse(lease, 2, None, 0.03)
        with self.assertRaisesRegex(Rejected, "old_input"):
            self.rover.pulse(lease, 1, "forward", 0.04)
        self.step(4, 20)
        self.assertEqual(self.rover.x, 0.85)

    def test_link_loss_stops_both_modes_and_rejects_old_lease(self):
        for mode, direction in (("MANUAL", "forward"), ("AUTO", None)):
            with self.subTest(mode=mode):
                self.rover.reset(0)
                lease = self.rover.arm(mode, 0)
                self.step(1, 50, lease, direction)
                x_at_cut = self.rover.x
                self.step(51, 90)
                self.assertAlmostEqual(self.rover.stopped_at, 0.8)
                self.assertLessEqual(self.rover.x - x_at_cut, 0.30 * 0.64)
                self.assertEqual(self.rover.reason, "link_timeout")
                with self.assertRaisesRegex(Rejected, "lease_expired"):
                    self.rover.pulse(lease, 91, direction, 0.91)

    def test_auto_stops_before_obstacle(self):
        lease = self.rover.arm("AUTO", 0)
        self.step(1, 800, lease)
        state = self.rover.snapshot(8)
        self.assertEqual(state["reason"], "obstacle")
        self.assertEqual(state["collisions"], 0)
        self.assertTrue(330 <= state["tof_mm"] <= 350, state)

    def test_stale_tof_requires_new_arm_after_recovery(self):
        lease = self.rover.arm("AUTO", 0)
        self.step(1, 50, lease)
        self.rover.set_scenario("tof_drop", True, 0.50)
        self.step(51, 100, lease)
        self.assertEqual(self.rover.reason, "sensor_stale")
        self.assertLessEqual(self.rover.stopped_at, 0.81)
        with self.assertRaisesRegex(Rejected, "sensor_stale"):
            self.rover.arm("AUTO", 1)
        self.rover.set_scenario("tof_drop", False, 1.01)
        self.step(101, 120)
        self.assertEqual(self.rover.mode, "STOP")
        self.assertIsNone(self.rover.lease)

    def test_ir_triggers_stop_on_next_tick(self):
        lease = self.rover.arm("MANUAL", 0)
        self.step(1, 50, lease, "forward")
        self.rover.set_scenario("ir_trigger", True, 0.50)
        self.step(51, 51)
        self.assertEqual(self.rover.reason, "obstacle")
        self.assertEqual(self.rover.collisions, 0)


if __name__ == "__main__":
    unittest.main()
