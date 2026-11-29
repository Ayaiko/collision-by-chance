"""SimulatedNodeTransport: frames valid per contract, oracle-driven status, clock-safe."""
import unittest

from gateway.rover_v1.serial_bridge import SerialBridge
from gateway.rover_v1.serial_contract import LineDecoder, encode
from gateway.rover_v1.sim_node import SimulatedNodeTransport


class TickingClock:
    """Advances on every read, like a real monotonic clock between two calls."""

    def __init__(self, t=1000, step=1):
        self.t, self.step = t, step

    def __call__(self):
        self.t += self.step
        return self.t


class SimNodeTest(unittest.TestCase):
    def test_telemetry_with_a_clock_that_moves_between_calls(self):
        node = SimulatedNodeTransport(TickingClock())
        frames, errors = LineDecoder().feed(node.read(4096, 0))
        self.assertEqual(errors, [])
        self.assertEqual([f["type"] for f in frames], ["hello", "telemetry"])

    def test_labelled_simulated_and_frames_carry_simulated_flag(self):
        node = SimulatedNodeTransport(TickingClock())
        self.assertTrue(node.simulated)
        frames, _ = LineDecoder().feed(node.read(4096, 0))
        self.assertTrue(frames[1]["simulated"])

    def test_malformed_command_is_answered_with_rejected_stop_status(self):
        clock = TickingClock()
        node = SimulatedNodeTransport(clock)
        node.read(4096, 0)
        node.write(b'{"v":1,"type":"drive"}\n')
        frames, _ = LineDecoder().feed(node.read(4096, 0))
        status = [f for f in frames if f["type"] == "status"][-1]
        self.assertEqual((status["accepted"], status["actual_action"], status["reason"]),
                         (False, "STOP", "malformed"))

    def test_drive_without_arm_is_refused_by_the_oracle(self):
        clock = TickingClock(step=5)
        node = SimulatedNodeTransport(clock)
        bridge = SerialBridge(node, clock)
        bridge.poll()
        seq = bridge.latest_telemetry["seq"]
        node.write(encode({"v": 1, "type": "drive", "boot_id": node.boot_id, "session_id": "x",
                           "command_id": "d1", "seq": 2, "observed_seq": seq,
                           "action": "FORWARD", "speed_pct": 20, "ttl_ms": 300}))
        frames, _ = LineDecoder().feed(node.read(4096, 0))
        status = [f for f in frames if f["type"] == "status"][-1]
        self.assertEqual((status["accepted"], status["actual_action"]), (False, "STOP"))


if __name__ == "__main__":
    unittest.main()
