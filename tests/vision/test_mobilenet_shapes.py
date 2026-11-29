import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from gateway.rover_v1 import mobilenet_shapes as mobile
from gateway.rover_v1.interfaces import Frame


class MobileNetShapeTests(unittest.TestCase):
    def test_scores_and_unknown_from_transparent_file(self):
        image = Image.new("RGBA", (128, 96), (0, 0, 255, 0))
        ImageDraw.Draw(image).rectangle((30, 22, 59, 51), fill=(0, 160, 0, 255))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "alpha.png"
            image.save(path)
            image = mobile.read_rgb(path)
        self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
        frame = Frame(8, 10, image.width, image.height, image.tobytes())
        classify = lambda tensor: ("circle", 0.89)
        (accepted,) = mobile.detect(frame, classify)
        self.assertEqual(
            (accepted["label"], accepted["bbox_xyxy"]),
            ("green_circle", (30, 22, 60, 52)),
        )
        (rejected,) = mobile.detect(frame, classify, min_score=0.9)
        self.assertEqual((rejected["label"], rejected["score"]), ("unknown", 0.89))
        (boundary,) = mobile.detect(frame, classify, min_score=0.89)
        self.assertEqual(boundary["label"], "green_circle")
        with self.assertRaises(ValueError):
            mobile.detect(frame, classify, min_score=float("nan"))

    def test_crop_padding_and_normalized_channel_order(self):
        image = Image.new("RGB", (80, 32), (0, 255, 255))
        ImageDraw.Draw(image).rectangle((0, 0, 19, 19), fill=(255, 0, 0))
        tensor = mobile.input_tensor(image, (0, 0, 20, 20))
        self.assertEqual((tensor.shape, tensor.dtype), ((1, 3, 224, 224), np.float32))
        np.testing.assert_array_equal(tensor[0, :, 0, 0], [1, -1, -1])
        np.testing.assert_array_equal(tensor[0, :, 223, 223], [-1, 1, 1])

    def test_tall_narrow_image_matches_edge_extended_reference(self):
        image = np.random.default_rng(42).integers(0, 255, (400, 30, 3), dtype=np.uint8)
        # The 300-pixel box expands to a 450x450 window centered at (15,200).
        reference = np.pad(image, ((25, 25), (210, 210), (0, 0)), mode="edge")
        resized = Image.fromarray(reference).resize(
            (256, 256), Image.Resampling.BILINEAR
        )
        rgb = np.asarray(resized)[16:240, 16:240].astype(np.float32)
        expected = ((rgb / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)[None]
        actual = mobile.input_tensor(Image.fromarray(image), (0, 50, 30, 350))
        np.testing.assert_array_equal(actual, expected)

    def test_wrong_model_rejected_before_inference(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "other.onnx"
            path.write_bytes(b"not the validated model")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                mobile.load_model(path)
