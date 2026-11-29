import unittest

import cv2
import numpy as np

from gateway.rover_v1 import color_shapes
from gateway.rover_v1.interfaces import Frame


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

    def test_small_print_with_dark_outline_and_inset_square(self):
        rgb = np.full((120, 220, 3), 208, np.uint8)
        # Dark print defines the triangle while the red interior spans just 5 pixels.
        cv2.fillConvexPoly(rgb, np.int32([(43, 41), (38, 50), (48, 50)]), (28, 28, 32))
        cv2.circle(rgb, (43, 47), 2, (145, 38, 60), -1)
        # The inner blue mark and surrounding board are distinct filled components.
        cv2.rectangle(rgb, (110, 22), (190, 80), (25, 90, 165), -1)
        cv2.rectangle(rgb, (140, 42), (157, 60), (225, 225, 225), -1)
        cv2.rectangle(rgb, (145, 47), (152, 54), (25, 90, 165), -1)
        detections = color_shapes.detect(frame_of(rgb))
        red = [d for d in detections if d["label"] == "red_triangle"]
        blue = [
            d
            for d in detections
            if d["label"] == "blue_square" and d["bbox_xyxy"][0] > 130
        ]
        self.assertEqual(len(red), 1)
        self.assertLessEqual(red[0]["bbox_xyxy"][0], 40)
        self.assertEqual(len(blue), 1)

    def test_wrong_shape_on_light_backing_is_not_promoted_by_color(self):
        rgb = np.full((100, 140, 3), 210, np.uint8)
        cv2.circle(rgb, (30, 30), 5, (30, 30, 30), -1)
        cv2.circle(rgb, (30, 30), 3, (150, 32, 50), -1)
        cv2.fillConvexPoly(rgb, np.int32([(67, 23), (61, 34), (73, 34)]), (24, 46, 150))
        targets = [
            d for d in color_shapes.detect(frame_of(rgb)) if d["label"] != "unknown"
        ]
        self.assertEqual(targets, [])

    def test_distinct_primary_triangles_with_overlapping_boxes_both_survive(self):
        rgb = np.full((110, 110, 3), 210, np.uint8)
        for points in ([(20, 20), (80, 20), (20, 80)], [(26, 85), (85, 85), (85, 26)]):
            cv2.fillConvexPoly(rgb, np.int32(points), (190, 16, 25))
        rows = color_shapes.detect(frame_of(rgb))
        self.assertEqual(sum(d["label"] == "red_triangle" for d in rows), 2)

    def test_dense_small_marks_have_bounded_refinement_and_keep_primary_target(self):
        from unittest.mock import patch

        rgb = np.full((300, 400, 3), 210, np.uint8)
        for y in range(12, 275, 12):
            for x in range(12, 280, 12):
                cv2.circle(rgb, (x, y), 2, (160, 8, 22), -1)
        cv2.circle(rgb, (345, 160), 27, (12, 168, 25), -1)
        with patch.object(
            color_shapes, "_small_ink", wraps=color_shapes._small_ink
        ) as refine:
            result = color_shapes.detect(frame_of(rgb))
        self.assertLessEqual(refine.call_count, 32)
        self.assertEqual(
            [d["label"] for d in result if d["label"] != "unknown"], ["green_circle"]
        )

    def test_dim_printed_targets_and_decoys_survive_fragmented_value_mask(self):
        rgb = np.full((105, 270, 3), 95, np.uint8)
        red, green, blue = (34, 8, 12), (10, 33, 16), (10, 17, 37)
        cv2.fillConvexPoly(rgb, np.int32([(14, 47), (49, 30), (39, 57)]), red)
        cv2.circle(rgb, (77, 44), 14, green, -1)
        cv2.fillConvexPoly(
            rgb, np.int32([(113, 29), (138, 37), (130, 61), (106, 52)]), blue
        )
        cv2.circle(rgb, (163, 43), 13, red, -1)
        cv2.rectangle(rgb, (190, 29), (215, 54), green, -1)
        cv2.fillConvexPoly(rgb, np.int32([(232, 56), (243, 29), (258, 55)]), blue)
        # Uneven illumination crosses the ordinary HSV value cutoff in bands.
        rgb[:, ::4] = np.clip(rgb[:, ::4].astype(np.int16) + 10, 0, 255)
        rows = [
            d for d in color_shapes.detect(frame_of(rgb)) if d["label"] != "unknown"
        ]
        self.assertCountEqual(
            [d["label"] for d in rows], ["red_triangle", "green_circle", "blue_square"]
        )
        self.assertTrue(all(d["bbox_xyxy"][0] < 140 for d in rows))

    def test_dim_triangle_can_overlap_a_different_bright_triangles_box(self):
        rgb = np.full((130, 130, 3), 190, np.uint8)
        cv2.fillConvexPoly(rgb, np.int32([(20, 20), (80, 20), (20, 80)]), (180, 20, 23))
        cv2.fillConvexPoly(rgb, np.int32([(26, 85), (85, 85), (85, 26)]), (34, 8, 12))
        rows = color_shapes.detect(frame_of(rgb))
        self.assertEqual(sum(d["label"] == "red_triangle" for d in rows), 2)

    def test_magenta_triangle_is_not_promoted_as_burgundy(self):
        for hue in (165, 168):
            with self.subTest(hue=hue):
                hsv = np.full((95, 110, 3), (0, 0, 190), np.uint8)
                cv2.fillConvexPoly(
                    hsv, np.int32([(16, 55), (78, 24), (62, 69)]), (hue, 220, 155)
                )
                rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
                rows = color_shapes.detect(frame_of(rgb))
                self.assertFalse(any(d["label"] == "red_triangle" for d in rows))

    def test_screen_and_tabletop_tangram_triangles_remain_distinct_in_dim_light(self):
        from pathlib import Path

        path = (
            Path(__file__).parent
            / "fixtures/small-tilted-2/images/commons-63144086.jpg"
        )
        rgb = cv2.cvtColor(color_shapes.read_bgr(path), cv2.COLOR_BGR2RGB)
        dim = cv2.GaussianBlur((rgb * 0.55).astype(np.uint8), (3, 3), 0.7)
        triangles = sorted(
            d["bbox_xyxy"]
            for d in color_shapes.detect(frame_of(dim))
            if d["label"] == "red_triangle"
        )
        self.assertEqual(len(triangles), 2)
        for x, y in [(151, 129), (171, 285)]:
            self.assertTrue(
                any(
                    left <= x < right and top <= y < bottom
                    for left, top, right, bottom in triangles
                )
            )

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

    def test_warm_printed_red_triangles_reject_orange_and_muted_pink(self):
        hsv = np.full((100, 480, 3), (92, 18, 156), np.uint8)
        swatches = [
            (10, 132, 102),  # Printed red under the Pi camera.
            (11, 126, 92),
            (178, 145, 85),  # Red ink on the opposite side of the hue wrap.
            (21, 155, 139),  # Orange.
            (174, 91, 101),  # Pink under the same camera and light.
            (9, 200, 210),  # Bright saturated orange close to red hue.
        ]
        for i, hsv_color in enumerate(swatches):
            vertices = np.int32([(8, 17), (61, 42), (10, 70)]) + [i * 80, 0]
            cv2.fillConvexPoly(hsv, vertices.astype(np.int32), hsv_color)
        rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
        detections = color_shapes.detect(frame_of(rgb), calibrate_printed_red=True)
        accepted = sorted(
            d["bbox_xyxy"][0] for d in detections if d["label"] == "red_triangle"
        )
        self.assertEqual(accepted, [8, 88, 168])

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
