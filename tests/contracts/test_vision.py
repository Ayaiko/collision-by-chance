"""Target perception contract: symbol classification (pure) and the pretrained bottle
detector adapter with a fake network. No OpenCV, numpy or model is needed here; the
real cv2/model paths are pending (see docs/navigation-v1.md)."""
import json
import math
import unittest
from pathlib import Path

from gateway.rover_v1.interfaces import Frame
from gateway.rover_v1.navigation import TARGETS
from gateway.rover_v1.vision import (CombinedDetector, ModelMetadataError, PretrainedBottleDetector,
                                     ShapeFeatures, classify_shape, load_bottle_detector)

ROOT = Path(__file__).resolve().parents[2]


def feat(vertices, hue, area=4000.0, aspect=1.0, sat=0.8, val=0.7, circle=False):
    perimeter = 2 * math.sqrt(math.pi * area) if circle else (4 * math.sqrt(area) if vertices == 4 else 4.6 * math.sqrt(area))
    return ShapeFeatures(area, perimeter, vertices, aspect, hue, sat, val, (0, 0, 60, 60))


class SymbolTests(unittest.TestCase):
    def test_targets(self):
        self.assertEqual(classify_shape(feat(10, 120, circle=True))[0], "green_circle")
        self.assertEqual(classify_shape(feat(3, 2))[0], "red_triangle")
        self.assertEqual(classify_shape(feat(4, 225))[0], "blue_square")

    def test_confusers_are_unknown(self):
        for f in (feat(10, 2, circle=True),      # red circle
                  feat(3, 120),                   # green triangle
                  feat(4, 225, aspect=2.0),       # blue rectangle
                  feat(4, 225, sat=0.2),          # washed out / low light
                  feat(4, 225, area=100)):        # too small
            self.assertEqual(classify_shape(f), ("unknown", 0.0), f)


class FakeNet:
    def __init__(self, rows):
        self.rows, self.inputs = rows, []

    def setInput(self, blob):
        self.inputs.append(blob)

    def forward(self):
        return [[self.rows]]


FRAME = Frame(frame_id=9, captured_ms=100, width=640, height=480, rgb888=b"\x00" * 3)
LABELS = ["person", "bicycle", "bottle", "cup"]


class BottleDetectorTests(unittest.TestCase):
    def test_maps_class_ids_through_the_model_label_file(self):
        net = FakeNet([[0, 3, 0.81, 0.1, 0.2, 0.3, 0.6],   # offset 1 -> labels[2] = bottle
                       [0, 4, 0.99, 0.0, 0.0, 1.0, 1.0],   # cup: ignored
                       [0, 3, 0.20, 0.1, 0.2, 0.3, 0.6]])  # below threshold
        det = PretrainedBottleDetector(net, LABELS, label_offset=1, make_blob=lambda f: "blob")
        out = det(FRAME)
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0].label, out[0].confidence, out[0].bbox_xyxy, out[0].frame_id),
                         ("bottle", 0.81, (64, 96, 192, 288), 9))
        self.assertEqual(net.inputs, ["blob"])

    def test_metadata_is_required_not_guessed(self):
        with self.assertRaises(ModelMetadataError):
            PretrainedBottleDetector(FakeNet([]), ["person", "cup"], label_offset=1, make_blob=str)
        with self.assertRaises(ModelMetadataError):
            PretrainedBottleDetector(FakeNet([]), LABELS, label_offset=None, make_blob=str)
        with self.assertRaises(ModelMetadataError):
            load_bottle_detector("m", "c", "l", label_offset=1, input_size=(300, 300), cv2=None, np=None)

    def test_combined_detector_runs_all(self):
        a = lambda f: ("a",)  # noqa: E731
        b = lambda f: ("b", "c")  # noqa: E731
        self.assertEqual(CombinedDetector(a, b)(FRAME), ("a", "b", "c"))


class TargetContractTests(unittest.TestCase):
    def test_targets_file_matches_classifier_contract(self):
        targets = json.loads((ROOT / "shared/rover_v1/targets.json").read_text())["targets"]
        classes = json.loads((ROOT / "shared/rover_v1/classes.json").read_text())
        symbol = {k for k, v in targets.items() if v["source"] == "opencv_symbol"}
        self.assertEqual(symbol, set(classes["target_labels"]))
        self.assertEqual(targets["bottle"]["source"], "pretrained_detector")
        self.assertEqual(set(TARGETS), set(targets))


if __name__ == "__main__":
    unittest.main()
