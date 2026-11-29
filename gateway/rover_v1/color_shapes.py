"""OpenCV baseline for replaying rover sign images. Boxes are half-open xyxy pixels."""

import argparse
import json
import math
from pathlib import Path
from time import monotonic_ns, perf_counter

import cv2
import numpy as np

from .interfaces import Candidate, Frame


# OpenCV's 8-bit HSV hue spans 0..179 and red straddles both ends.
HUES = {"green": ((35, 89),), "red": ((0, 11), (169, 179)), "blue": ((94, 132),)}
TARGETS = {
    ("green", "circle"): "green_circle",
    ("red", "triangle"): "red_triangle",
    ("blue", "square"): "blue_square",
}


def proposals(frame):
    if (
        frame.width <= 0
        or frame.height <= 0
        or len(frame.rgb888) != frame.width * frame.height * 3
    ):
        raise ValueError("invalid RGB frame dimensions or byte length")
    rgb = np.frombuffer(frame.rgb888, np.uint8).reshape(frame.height, frame.width, 3)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    for color, bands in HUES.items():
        mask = np.zeros(hsv.shape[:2], np.uint8)
        for low, high in bands:
            mask |= cv2.inRange(hsv, (low, 62, 40), (high, 255, 255))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            if cv2.contourArea(contour) < max(36, frame.width * frame.height * 0.00015):
                continue
            x, y, w, h = cv2.boundingRect(contour)
            box = (x, y, x + w, y + h)
            crop = rgb[y : y + h, x : x + w]
            scale = 64 / max(w, h)
            size = (max(1, round(w * scale)), max(1, round(h * scale)))
            resized = cv2.resize(crop, size, interpolation=cv2.INTER_AREA)
            thumb = np.full((64, 64, 3), 255, np.uint8)
            left, top = (64 - size[0]) // 2, (64 - size[1]) // 2
            thumb[top : top + size[1], left : left + size[0]] = resized
            yield Candidate(frame.frame_id, box, thumb.tobytes()), color, contour


def extract(frame):
    return tuple(candidate for candidate, _, _ in proposals(frame))


def shape_of(contour):
    area = cv2.contourArea(contour)
    perimeter = cv2.arcLength(contour, True)
    poly = cv2.approxPolyDP(contour, 0.026 * perimeter, True)
    if area < 0.88 * cv2.contourArea(
        cv2.convexHull(contour)
    ) or not cv2.isContourConvex(poly):
        return "unknown"
    w, h = cv2.minAreaRect(contour)[1]
    aspect = min(w, h) / max(w, h)
    if len(poly) == 3 and aspect >= 0.45:
        return "triangle"
    if len(poly) == 4 and aspect >= 0.78 and area / (w * h) >= 0.83:
        return "square"
    if len(poly) >= 6 and aspect >= 0.76 and 4 * math.pi * area / perimeter**2 >= 0.78:
        return "circle"
    return "unknown"


def detect(frame):
    detections = []
    for candidate, color, contour in proposals(frame):
        shape = shape_of(contour)
        detections.append(
            {
                "bbox_xyxy": candidate.bbox_xyxy,
                "color": color,
                "shape": shape,
                "label": TARGETS.get((color, shape), "unknown"),
            }
        )
    return detections


def read_bgr(path):
    """Decode the stored raster, compositing transparent pixels on white."""
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise ValueError(f"Cannot read image: {path}")
    if image.dtype == np.uint16:
        image = (image // 257).astype(np.uint8)
    if image.dtype != np.uint8:
        raise ValueError(f"Unsupported image depth: {image.dtype}")
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.shape[2] == 4:
        alpha = image[:, :, 3:].astype(np.uint16)
        return ((image[:, :, :3] * alpha + 255 * (255 - alpha) + 127) // 255).astype(
            np.uint8
        )
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument(
        "--overlay", type=Path, help="write an annotated PNG to a new file"
    )
    args = parser.parse_args()
    try:
        bgr = read_bgr(args.image)
    except (ValueError, cv2.error) as error:
        parser.exit(1, f"{error}\n")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    frame = Frame(
        1, monotonic_ns() // 1_000_000, rgb.shape[1], rgb.shape[0], rgb.tobytes()
    )
    start = perf_counter()
    detections = detect(frame)
    elapsed_ms = (perf_counter() - start) * 1000
    if args.overlay:
        for item in detections:
            x, y, right, bottom = item["bbox_xyxy"]
            cv2.rectangle(bgr, (x, y), (right - 1, bottom - 1), (0, 180, 255), 2)
            cv2.putText(
                bgr,
                item["label"],
                (x, max(15, y - 3)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 100, 200),
                2,
            )
        try:
            ok, png = cv2.imencode(".png", bgr)
            if not ok:
                raise OSError("PNG encoding failed")
            with args.overlay.open("xb") as output:
                output.write(png.tobytes())
        except OSError as error:
            parser.exit(1, f"{error}\n")
    print(
        json.dumps(
            {
                "source": "file_replay",
                "image": str(args.image),
                "frame_id": frame.frame_id,
                "method": "opencv_color_shape",
                "processing_ms": round(elapsed_ms, 2),
                "detections": detections,
            }
        )
    )


if __name__ == "__main__":
    main()
