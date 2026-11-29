"""Offline file replay using the geometric-shapes MobileNetV2 ONNX export."""

import argparse
import hashlib
import json
import math
from pathlib import Path
from time import monotonic_ns, perf_counter

import cv2
import numpy as np
from PIL import Image

from .color_shapes import TARGETS, proposals, read_bgr
from .interfaces import Frame


MODEL_ID = "0-ma/mobilenet-v2-geometric-shapes"
REVISION = "5c20d0a309849386a4e573bc9c071886190b012d"
ONNX_SHA256 = "c7d8c24994f9dfc87272b1071afc459bbc1cd87abf04529440906222d338a13d"
# config.id2label contains the strings "1".."6"; the pinned model card names them.
SHAPES = ("none", "circle", "triangle", "square", "pentagon", "hexagon")


def read_rgb(path):
    return Image.fromarray(cv2.cvtColor(read_bgr(path), cv2.COLOR_BGR2RGB))


def _resize_axis(pixels, axis, before, after):
    pad = [(0, 0)] * 3
    pad[axis] = (before, after)
    if before or after:
        pixels = np.pad(pixels, pad, mode="edge")
    height, width = pixels.shape[:2]
    size = (width, 256) if axis == 0 else (256, height)
    return np.asarray(Image.fromarray(pixels).resize(size, Image.Resampling.BILINEAR))


def input_tensor(image, box):
    x1, y1, x2, y2 = box
    if not (0 <= x1 < x2 <= image.width and 0 <= y1 < y2 <= image.height):
        raise ValueError("invalid proposal box")
    side = math.ceil(1.5 * max(x2 - x1, y2 - y1))
    left, top = (x1 + x2 - side) // 2, (y1 + y2 - side) // 2
    right, bottom = left + side, top + side
    patch = image.crop(
        (max(0, left), max(0, top), min(image.width, right), min(image.height, bottom))
    )
    # Pillow resamples horizontally first. Extend rows in strips to avoid allocating
    # a full padded square for an image that is very narrow or very short.
    pixels = np.asarray(patch)
    horizontal = (max(0, -left), max(0, right - image.width))
    rows = np.empty((patch.height, 256, 3), dtype=np.uint8)
    for y in range(0, patch.height, 256):
        rows[y : y + 256] = _resize_axis(pixels[y : y + 256], 1, *horizontal)
    pixels = _resize_axis(rows, 0, max(0, -top), max(0, bottom - image.height))
    center = pixels[16:240, 16:240].astype(np.float32)
    return ((center / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)[None]


def load_model(path):
    with Path(path).open("rb") as source:
        digest = hashlib.sha256()
        for chunk in iter(lambda: source.read(1 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != ONNX_SHA256:
        raise ValueError(
            "unexpected model SHA-256; use the pinned geometric shapes export"
        )
    cv2.setNumThreads(2)
    cv2.ocl.setUseOpenCL(False)
    net = cv2.dnn.readNetFromONNX(str(path))
    net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)

    def classify(tensor):
        net.setInput(tensor)
        logits = net.forward().reshape(-1)
        if logits.shape != (len(SHAPES),) or not np.isfinite(logits).all():
            raise ValueError("expected six finite shape logits")
        index = int(logits.argmax())
        return SHAPES[index], float(1 / np.exp(logits - logits[index]).sum())

    return classify


def detect(frame, classify, min_score=0.0):
    if not 0.0 <= min_score <= 1.0:
        raise ValueError("min-score must be between 0 and 1")
    image = Image.frombytes("RGB", (frame.width, frame.height), frame.rgb888)
    detections = []
    for candidate, color, _ in proposals(frame):
        box = candidate.bbox_xyxy
        shape, score = classify(input_tensor(image, box))
        label = (
            TARGETS.get((color, shape), "unknown") if score >= min_score else "unknown"
        )
        detections.append(
            dict(bbox_xyxy=box, color=color, shape=shape, score=score, label=label)
        )
    return detections


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model", required=True, type=Path, help="validated local ONNX file"
    )
    parser.add_argument(
        "--min-score", type=float, default=0.0, help="minimum top shape probability"
    )
    parser.add_argument("image", type=Path)
    args = parser.parse_args()
    try:
        image = read_rgb(args.image)
        frame = Frame(
            1, monotonic_ns() // 1_000_000, image.width, image.height, image.tobytes()
        )
        classify = load_model(args.model)
        start = perf_counter()
        detections = detect(frame, classify, args.min_score)
    except (ValueError, OSError, cv2.error, Image.DecompressionBombError) as error:
        parser.exit(1, f"{error}\n")
    print(
        json.dumps(
            dict(
                source="file_replay",
                image=str(args.image),
                frame_id=1,
                method="hsv_mobilenet_v2",
                model=MODEL_ID,
                revision=REVISION,
                min_score=args.min_score,
                processing_ms=round((perf_counter() - start) * 1000, 3),
                detections=detections,
            )
        )
    )


if __name__ == "__main__":
    main()
