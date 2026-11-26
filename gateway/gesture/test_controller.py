import unittest
from urllib.error import URLError

from controller import GestureController

POINT = [("Pointing_Up", 0.9)]
PALM = [("Open_Palm", 0.9)]


class GestureTests(unittest.TestCase):
    def setUp(self):
        self.time = 0
        self.calls = []
        self.fail = False
        self.controller = GestureController(self.command, lambda: self.time)

    def command(self, action, **params):
        self.calls.append((action, params))
        if self.fail:
            raise URLError("test failure")
        return {"lease": "lease"}

    def frames(self, detections, count=1, age=0):
        for _ in range(count):
            self.time += 0.05
            outcome = self.controller.update(detections, self.time - age)
        return outcome

    def test_motion_requires_three_frames_and_sends_forward(self):
        self.assertEqual(self.frames(POINT, 2), "confirming")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.frames(POINT), "forward")
        self.assertEqual(self.calls[-1], ("pulse", {"lease": "lease", "seq": 1, "direction": "forward"}))

    def test_palm_wins_even_when_point_is_also_visible(self):
        self.frames(POINT, 3)
        self.assertEqual(self.frames(POINT + PALM), "stop")
        self.assertEqual(self.calls[-1][0], "stop")

    def test_no_hand_or_stale_frame_stops(self):
        for detections, age in (([], 0), (POINT, 0.21), ([("Pointing_Up", 0.25)], 0)):
            with self.subTest(detections=detections, age=age):
                self.frames(POINT, 3)
                self.assertEqual(self.frames(detections, age=age), "stop")
                self.assertEqual(self.frames(detections, age=age), "idle")

    def test_rejected_lease_requires_hand_release_before_retry(self):
        self.frames(POINT, 3)
        self.fail = True
        self.assertEqual(self.frames(POINT, 2), "waiting_for_release")
        self.fail = False
        calls = len(self.calls)
        self.frames(POINT, 8)
        self.assertEqual(len(self.calls), calls)
        self.frames([])
        self.assertEqual(self.frames(POINT, 3), "forward")
