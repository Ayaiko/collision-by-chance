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
            score([actual], [predicted])["blue_square"], dict(tp=2, fp=0, fn=0)
        )

    def test_duplicate_prediction_rows_are_invalid(self):
        row = {"file": "scene", "objects": []}
        with self.assertRaises(ValueError):
            score([row], [row, row])
