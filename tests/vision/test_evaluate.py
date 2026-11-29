import unittest

from evaluate import score


class ReplayScoreTests(unittest.TestCase):
    def test_overlapping_targets_get_distinct_predictions(self):
        def row(boxes):
            return {
                "file": "scene",
                "objects": [
                    {"label": "blue_square", "bbox_xyxy": box} for box in boxes
                ],
            }

        actual = row([(2, 0, 12, 10), (5, 0, 15, 10)])
        predicted = row([(2, 0, 12, 10), (0, 0, 10, 10)])
        self.assertEqual(
            score([actual], [predicted])["blue_square"], {"tp": 2, "fp": 0, "fn": 0}
        )

    def test_duplicate_prediction_rows_are_invalid(self):
        row = {"file": "scene", "objects": []}
        with self.assertRaises(ValueError):
            score([row], [row, row])

    def test_paired_results_track_changed_targets_despite_equal_recall(self):
        from evaluate import compare

        def target(x, small, tilted):
            return {
                "label": "red_triangle",
                "bbox_xyxy": [x, 0, x + 8, 8],
                "small": small,
                "tilted": tilted,
            }

        a, b, extra = (
            target(0, True, False),
            target(20, True, True),
            target(40, False, True),
        )
        truth = [{"file": "scene", "objects": [a, b]}]
        old = [{"file": "scene", "objects": [a]}]
        new = [{"file": "scene", "objects": [b, extra]}]
        result = compare(truth, old, new)
        self.assertEqual(
            result["by_subset"]["all"],
            {"targets": 2, "before": 1, "after": 1, "gained": 1, "lost": 1},
        )
        self.assertEqual(result["by_subset"]["tilted"]["gained"], 1)
        self.assertEqual(result["by_subset"]["small"]["lost"], 1)
        self.assertEqual(
            result["changes"]["scene"],
            {"gained": [1], "lost": [0], "false_before": [], "false_after": [1]},
        )

    def test_subset_flags_require_boolean_values_on_targets(self):
        from evaluate import compare

        row = {
            "file": "sample.png",
            "objects": [
                {
                    "label": "blue_square",
                    "bbox_xyxy": [0, 0, 3, 3],
                    "small": "false",
                    "tilted": False,
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, r"sample.png.*object 0.*small"):
            compare([row], [row], [row])
