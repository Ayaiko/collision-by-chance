"""Exported-model manifest must match the class-order contract before deployment."""
import copy
import unittest

from gateway.rover_v1.model_manifest import ManifestError, validate_manifest

GOOD = {
    "version": 1,
    "model_file": "symbol_cnn_int8.tflite",
    "labels": ["green_circle", "red_triangle", "blue_square", "unknown"],
    "input": {"width": 64, "height": 64, "channels": 3, "color_order": "RGB", "dtype": "uint8"},
    "normalization": {"scale": 1.0, "zero_point": 0},
    "trained_on": "dataset-2026-12-01",
    "metrics": None,
}


class ManifestTests(unittest.TestCase):
    def test_good_manifest(self):
        self.assertEqual(validate_manifest(GOOD)["labels"][3], "unknown")

    def test_class_order_must_match_contract(self):
        m = copy.deepcopy(GOOD)
        m["labels"] = ["red_triangle", "green_circle", "blue_square", "unknown"]
        with self.assertRaisesRegex(ManifestError, "label_order"):
            validate_manifest(m)

    def test_input_shape_must_match_contract(self):
        for key, value in (("width", 96), ("channels", 1), ("color_order", "BGR"), ("dtype", "float32")):
            with self.subTest(key=key):
                m = copy.deepcopy(GOOD); m["input"][key] = value
                with self.assertRaisesRegex(ManifestError, "input"):
                    validate_manifest(m)

    def test_normalization_must_be_declared(self):
        for bad in (None, "", "assume_0_1", {}):
            with self.subTest(bad=bad):
                m = copy.deepcopy(GOOD); m["normalization"] = bad
                with self.assertRaisesRegex(ManifestError, "normalization"):
                    validate_manifest(m)

    def test_missing_fields(self):
        for key in ("labels", "input", "normalization", "model_file"):
            with self.subTest(key=key):
                m = copy.deepcopy(GOOD); del m[key]
                with self.assertRaises(ManifestError):
                    validate_manifest(m)

    def test_metrics_cannot_be_claimed_without_evaluation_set(self):
        m = copy.deepcopy(GOOD); m["metrics"] = {"accuracy": 0.99}
        with self.assertRaisesRegex(ManifestError, "metrics"):
            validate_manifest(m)
        m["metrics"] = {"accuracy": 0.9, "evaluation_set": "heldout-session-3", "n": 120}
        validate_manifest(m)


if __name__ == "__main__":
    unittest.main()
