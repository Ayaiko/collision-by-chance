import unittest

import cv2
import numpy as np

from gateway.rover_v1.interfaces import Frame
from gateway.rover_v1 import color_shapes


def frame_of(rgb):
    height, width = rgb.shape[:2]
    return Frame(7, 125, width, height, rgb.tobytes())


class ColorShapeTests(unittest.TestCase):
    def test_three_targets_one_decoy_and_pixel_boxes(self):
        rgb = np.full((120, 400, 3), 230, np.uint8)
        cv2.circle(rgb, (50, 60), 30, (0, 170, 0), -1)
        cv2.fillConvexPoly(
            rgb, np.int32([(115, 90), (150, 30), (185, 90)]), (210, 0, 0)
        )
        cv2.rectangle(rgb, (215, 30), (275, 90), (0, 0, 210), -1)
        cv2.circle(rgb, (345, 60), 30, (210, 0, 0), -1)
        result = sorted(
            color_shapes.detect(frame_of(rgb)), key=lambda d: d["bbox_xyxy"][0]
        )
        self.assertEqual(
            [d["label"] for d in result],
            ["green_circle", "red_triangle", "blue_square", "unknown"],
        )
        self.assertEqual(result[2]["bbox_xyxy"], (215, 30, 276, 91))
        candidates = color_shapes.extract(frame_of(rgb))
        self.assertEqual(len(candidates), 4)
        for c in candidates:
            self.assertEqual((c.frame_id, len(c.rgb64)), (7, 64 * 64 * 3))

    def test_small_signs_on_paper_leave_legacy_proposals_unchanged(self):
        rgb = np.full((720, 1280, 3), 220, np.uint8)
        cv2.circle(rgb, (50, 50), 5, (20, 170, 30), -1)
        cv2.fillConvexPoly(rgb, np.int32([(80, 58), (86, 46), (92, 58)]), (200, 20, 20))
        cv2.rectangle(rgb, (110, 46), (118, 54), (30, 60, 200), -1)
        cv2.rectangle(rgb, (135, 46), (137, 48), (30, 60, 200), -1)
        frame = frame_of(rgb)
        self.assertEqual(color_shapes.extract(frame), ())
        found = {
            d["label"] for d in color_shapes.detect(frame) if d["label"] != "unknown"
        }
        self.assertEqual(found, {"green_circle", "red_triangle", "blue_square"})

    def test_tilted_circle_and_quad_retain_shape_and_reject_distractors(self):
        rgb = np.full((130, 420, 3), 230, np.uint8)
        cv2.ellipse(rgb, (52, 65), (36, 20), 24, 0, 360, (15, 145, 30), -1)
        cv2.fillConvexPoly(
            rgb, np.int32([(108, 36), (141, 44), (151, 97), (116, 90)]), (35, 65, 190)
        )
        cv2.fillConvexPoly(
            rgb, np.int32([(190, 36), (223, 44), (233, 97), (198, 90)]), (15, 145, 30)
        )
        cv2.ellipse(rgb, (285, 65), (36, 20), 24, 0, 360, (35, 65, 190), -1)
        cv2.rectangle(rgb, (344, 48), (400, 80), (35, 65, 190), -1)
        rows = sorted(
            color_shapes.detect(frame_of(rgb)), key=lambda d: d["bbox_xyxy"][0]
        )
        self.assertEqual(
            [d["label"] for d in rows],
            ["green_circle", "blue_square", "unknown", "unknown", "unknown"],
        )

    def test_rotating_a_small_blue_rectangle_does_not_make_it_a_square(self):
        for width, height in [(32, 20), (22, 12)]:
            for angle in (0, 10, 20, 30, 40):
                with self.subTest(width=width, height=height, angle=angle):
                    rgb = np.full((130, 130, 3), 230, np.uint8)
                    corners = cv2.boxPoints(((65, 65), (width, height), angle))
                    cv2.fillConvexPoly(
                        rgb, np.rint(corners).astype(np.int32), (35, 65, 190)
                    )
                    (detection,) = color_shapes.detect(frame_of(rgb))
                    self.assertEqual(detection["label"], "unknown")

    def test_orange_triangle_and_hollow_blue_frame_remain_unknown(self):
        hsv = np.full((100, 210, 3), (0, 0, 220), np.uint8)
        cv2.fillConvexPoly(hsv, np.int32([(12, 84), (48, 18), (85, 84)]), (9, 200, 210))
        cv2.rectangle(hsv, (115, 16), (183, 84), (105, 190, 175), 8)
        rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
        rows = color_shapes.detect(frame_of(rgb))
        self.assertEqual([d["label"] for d in rows], ["unknown", "unknown"])

    def test_gray_image_and_malformed_frame(self):
        self.assertEqual(
            color_shapes.detect(frame_of(np.full((240, 320, 3), 120, np.uint8))), []
        )
        with self.assertRaises(ValueError):
            color_shapes.extract(Frame(1, 0, 30, 80, b""))

    def test_panoramic_strip_has_bounded_thumbnail_allocation(self):
        from unittest.mock import patch

        original = np.full

        def bounded(shape, *args, **kwargs):
            self.assertLessEqual(max(shape[:2]), 64)
            return original(shape, *args, **kwargs)

        rgb = np.zeros((30, 4096, 3), np.uint8)
        rgb[10:15, :, 0] = 220
        with patch.object(color_shapes.np, "full", side_effect=bounded):
            self.assertEqual(len(color_shapes.extract(frame_of(rgb))), 1)

    def test_invisible_colored_pixels_do_not_produce_a_target(self):
        import tempfile
        from pathlib import Path

        bgra = np.zeros((100, 100, 4), np.uint8)
        cv2.circle(bgra, (50, 50), 20, (0, 180, 0, 0), -1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "transparent.png"
            self.assertTrue(cv2.imwrite(str(path), bgra))
            bgr = color_shapes.read_bgr(path)
        self.assertTrue(np.all(bgr == 255))
