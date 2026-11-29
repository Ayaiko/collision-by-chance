"""Run the navigation detector with the actual OpenCV CPU implementation."""

import unittest

import cv2
import numpy as np

from gateway.rover_v1.interfaces import Frame
from gateway.rover_v1.vision import OpenCvSymbolDetector


class NavigationOpenCvTest(unittest.TestCase):
    def test_red_triangle_is_a_valid_detection_for_the_mission(self):
        rgb = np.full((160, 160, 3), 240, dtype=np.uint8)
        vertices = np.array([(10, 110), (145, 110), (75, 30)], dtype=np.int32)
        cv2.fillConvexPoly(rgb, vertices, (230, 15, 15))
        frame = Frame(42, 1000, 160, 160, rgb.tobytes())

        detected = OpenCvSymbolDetector(cv2, np)(frame)

        self.assertEqual(len(detected), 1)
        item = detected[0]
        self.assertEqual((item.frame_id, item.label, item.valid), (42, "red_triangle", True))
        self.assertEqual(item.bbox_xyxy, (10, 30, 146, 111))
        self.assertGreaterEqual(item.confidence, 0.7)
