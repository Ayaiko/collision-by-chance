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


def _proposal_floor(frame):
    return max(36, frame.width * frame.height * 0.00015)


def _components(frame, minimum_area):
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
            area = cv2.contourArea(contour)
            if area >= minimum_area:
                yield rgb, hsv, mask, color, contour, area


def proposals(frame):
    for rgb, _, _, color, contour, _ in _components(frame, _proposal_floor(frame)):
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


def _sheared_quad(polygon):
    vertices = polygon.reshape(4, 2).astype(np.float64)
    edges = np.roll(vertices, -1, axis=0) - vertices
    lengths = np.linalg.norm(edges, axis=1)
    directions = edges / lengths[:, None]
    cosines = np.abs(np.sum(directions * np.roll(directions, 1, axis=0), axis=1))
    # Require two corners visibly different from 90 degrees. The displacement
    # must exceed the pixel rounding uncertainty on the shortest fitted edge.
    tolerance = max(math.sin(math.radians(10)), 1.5 / lengths.min())
    return np.count_nonzero(cosines > tolerance) >= 2


def shape_of(contour):
    area = cv2.contourArea(contour)
    hull = cv2.convexHull(contour)
    hull_area = cv2.contourArea(hull)
    if area <= 0 or area < 0.88 * hull_area:
        return "unknown"
    width, height = cv2.minAreaRect(hull)[1]
    aspect = min(width, height) / max(width, height)
    if aspect < 0.45:
        return "unknown"
    fill = area / (width * height)
    if fill < 0.68:
        triangle_area, _ = cv2.minEnclosingTriangle(hull)
        if triangle_area > 0 and area >= 0.83 * triangle_area:
            return "triangle"
    polygon = cv2.approxPolyDP(hull, 0.035 * cv2.arcLength(hull, True), True)
    # Pixel stair steps truncate the fitted corners more on small signs.
    quad_coverage = 0.82 if min(width, height) < 30 else 0.89
    if (
        len(polygon) == 4
        and fill >= 0.74
        and cv2.contourArea(polygon) >= quad_coverage * hull_area
    ):
        # A narrow right-angled rectangle is ambiguous. Shear supplies additional
        # perspective evidence when a tilted square has unequal apparent sides.
        if aspect >= 0.75 or (aspect >= 0.50 and _sheared_quad(polygon)):
            return "square"
    if len(polygon) >= 6 and 0.68 <= fill <= 0.86 and len(contour) >= 5:
        major, minor = cv2.fitEllipse(contour)[1]
        ellipse_area = math.pi * major * minor / 4
        min_coverage = 0.91 if max(width, height) <= 14 and aspect >= 0.80 else 0.96
        if ellipse_area > 0 and min_coverage <= area / ellipse_area <= 1.05:
            return "circle"
    return "unknown"


def _small_print(hsv, box):
    # Below the normal proposal floor, require a saturated mark on a neutral
    # surround. This avoids treating small fragments of colored clutter as signs.
    x, y, w, h = box
    if min(w, h) < 6:
        return False
    margin = max(2, min(w, h) // 3)
    left, top = max(0, x - margin), max(0, y - margin)
    patch = hsv[top : y + h + margin, left : x + w + margin]
    neutral = (patch[:, :, 1] <= 85) & (patch[:, :, 2] >= 60)
    neutral[y - top : y - top + h, x - left : x - left + w] = False
    surround = neutral.size - w * h
    core = hsv[y + h // 2, x + w // 2]
    return (
        surround > 0 and core[1] >= 110 and np.count_nonzero(neutral) >= 0.66 * surround
    )


def _filled_color(hsv, mask, color, contour, box):
    # RETR_EXTERNAL ignores holes and printed patterns. Check the observed
    # color inside the silhouette before accepting its outer shape.
    x, y, w, h = box
    interior = np.zeros((h, w), np.uint8)
    cv2.drawContours(interior, [contour], -1, 255, -1, offset=(-x, -y))
    colored = mask[y : y + h, x : x + w]
    if cv2.countNonZero(cv2.bitwise_and(colored, interior)) < 0.84 * cv2.countNonZero(
        interior
    ):
        return False
    if color == "red":
        hue = hsv[y : y + h, x : x + w, 0]
        strong_red = ((hue <= 7) | (hue >= 173)) & (interior != 0) & (colored != 0)
        return np.count_nonzero(strong_red) >= 0.60 * cv2.countNonZero(interior)
    return True


def detect(frame):
    detections = []
    floor = _proposal_floor(frame)
    for _, hsv, mask, color, contour, area in _components(frame, 18):
        box = cv2.boundingRect(contour)
        if area < floor and not _small_print(hsv, box):
            continue
        shape = shape_of(contour)
        x, y, w, h = box
        label = TARGETS.get((color, shape), "unknown")
        if label != "unknown" and not _filled_color(hsv, mask, color, contour, box):
            label = "unknown"
        detections.append(
            {
                "bbox_xyxy": (x, y, x + w, y + h),
                "color": color,
                "shape": shape,
                "label": label,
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
