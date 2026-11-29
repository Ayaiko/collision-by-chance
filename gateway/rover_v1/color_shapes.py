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


def _frame_pixels(frame):
    if (
        frame.width <= 0
        or frame.height <= 0
        or len(frame.rgb888) != frame.width * frame.height * 3
    ):
        raise ValueError("invalid RGB frame dimensions or byte length")
    rgb = np.frombuffer(frame.rgb888, np.uint8).reshape(frame.height, frame.width, 3)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return rgb, hsv


def _components(frame, minimum_area, *, printed=False, dim=False, pixels=None):
    rgb, hsv = _frame_pixels(frame) if pixels is None else pixels
    chromatic = (
        (hsv[:, :, 1].astype(np.uint16) * hsv[:, :, 2] >= 3000).astype(np.uint8)
        if dim
        else None
    )
    for color, bands in HUES.items():
        mask = np.zeros(hsv.shape[:2], np.uint8)
        if printed and color == "red":
            bands = ((0, 11), (153 if dim else 163, 179))
        for low, high in bands:
            mask |= cv2.inRange(
                hsv, (low, 45 if dim else 62, 15 if dim else 40), (high, 255, 255)
            )
        if dim:
            mask *= chromatic
        # A light printed panel can be entirely enclosed by a board of the
        # same hue. Its colored mark remains a separate foreground component.
        retrieval = cv2.RETR_CCOMP if printed else cv2.RETR_EXTERNAL
        contours, hierarchy = cv2.findContours(mask, retrieval, cv2.CHAIN_APPROX_SIMPLE)
        for index, contour in enumerate(contours):
            if printed and hierarchy[0, index, 3] >= 0:
                continue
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
    quad_coverage = 0.80 if min(width, height) < 30 else 0.89
    # A narrow rectangle needs additional evidence of perspective distortion.
    if (
        len(polygon) == 4
        and (fill >= 0.74 or (fill >= 0.60 and area >= 0.90 * hull_area))
        and cv2.contourArea(polygon) >= quad_coverage * hull_area
        and (
            (aspect >= 0.75 and fill >= 0.74)
            or (aspect >= 0.50 and _sheared_quad(polygon))
        )
    ):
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
        strong_red = ((hue <= 7) | (hue >= 169)) & (interior != 0) & (colored != 0)
        return np.count_nonzero(strong_red) >= 0.60 * cv2.countNonZero(interior)
    return True


def _ink_contour(gray, seed_center, core, backing):
    # Interpolate before thresholding to retain subpixel edge positions.
    # A darker cutoff can separate the mark when a shadow touches the panel.
    scale = 4
    large = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    center = tuple((coord + 0.5) * scale for coord in seed_center)
    for fraction in (0.5, 1 / 3):
        mask = (large < core + fraction * (backing - core)).astype(np.uint8)
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        nested = [c for c in contours if cv2.pointPolygonTest(c, center, False) >= 0]
        if nested:
            contour = min(nested, key=cv2.contourArea)
            x, y, w, h = cv2.boundingRect(contour)
            if x > 0 and y > 0 and x + w < mask.shape[1] and y + h < mask.shape[0]:
                return contour, tuple(round(v / scale) for v in (x, y, x + w, y + h))
    return None


def _rank_seeds(hsv, gray, seeds):
    """Select small colored seeds in a light surround before fitting any contours."""
    if not seeds:
        return []
    x, y, w, h = np.asarray([seed for _, seed, _ in seeds]).T
    cx, cy = x + w // 2, y + h // 2
    core = gray[cy, cx].astype(np.int16)
    hue, saturation, value = hsv[cy, cx].T
    colors = np.asarray([color for color, _, _ in seeds])
    eligible = (saturation >= 77) & (value >= 40)
    eligible &= (
        ((colors == "red") & ((hue <= 7) | (hue >= 163)))
        | ((colors == "blue") & (hue >= 94) & (hue <= 132))
        | ((colors == "green") & (hue >= 35) & (hue <= 89))
    )

    # The frame around the ink may be only one pixel wide. Sample just outside
    # each edge and slightly farther out, keeping the strongest neutral support.
    height, width = gray.shape
    contrast = np.zeros((4, len(seeds)), np.int16)
    for margin in (1, 3):
        xs = np.stack(
            [
                np.maximum(x - margin, 0),
                np.minimum(x + w - 1 + margin, width - 1),
                cx,
                cx,
            ]
        )
        ys = np.stack(
            [
                cy,
                cy,
                np.maximum(y - margin, 0),
                np.minimum(y + h - 1 + margin, height - 1),
            ]
        )
        delta = gray[ys, xs].astype(np.int16) - core
        delta[hsv[ys, xs, 1] > 100] = 0
        np.maximum(contrast, delta, out=contrast)
    support = (contrast > 25).sum(axis=0)
    brightness = np.sort(contrast, axis=0)[-2]
    indices = np.flatnonzero(eligible)
    order = np.lexsort(
        (
            x[indices],
            y[indices],
            -saturation[indices].astype(int),
            -brightness[indices],
            -support[indices],
        )
    )
    return [seeds[i] for i in indices[order[:32]]]


def _small_ink(hsv, luminance, color, seed):
    """Recover a dark silhouette around a small chromatic core using its local backing."""
    x, y, w, h = seed
    cx, cy = x + w // 2, y + h // 2
    margin = max(4, round(0.8 * max(w, h)))
    left, top = max(0, x - margin - 2), max(0, y - margin - 2)
    sl = np.s_[top : y + h + margin + 2, left : x + w + margin + 2]
    gray = luminance[sl]
    near = np.s_[
        max(0, y - top - margin) : y - top + h + margin,
        max(0, x - left - margin) : x - left + w + margin,
    ]
    neutral = gray[near][hsv[sl][near][:, :, 1] < 100]
    if neutral.size < 5:
        return None
    core = np.percentile(gray[y - top : y - top + h, x - left : x - left + w], 25)
    backing = np.percentile(neutral, 70)
    if backing - core < 35:
        return None
    ink = _ink_contour(gray, (cx - left, cy - top), core, backing)
    if ink is None:
        return None
    contour, (x1, y1, x2, y2) = ink
    bw, bh = x2 - x1, y2 - y1
    if min(bw, bh) < 4 or bw > 2 * w + 2 or bh > 2 * h + 2:
        return None
    box = (left + x1, top + y1, left + x2, top + y2)
    # Require a light, low-chroma surround immediately outside the recovered
    # silhouette. A colored seed alone gives no evidence of its shape.
    x1, y1, x2, y2 = box
    l, t = max(0, x1 - 2), max(0, y1 - 2)
    surround = hsv[t : y2 + 2, l : x2 + 2]
    light = (surround[:, :, 1] <= 90) & (surround[:, :, 2] >= 65)
    light[y1 - t : y2 - t, x1 - l : x2 - l] = False
    ring_area = light.size - bw * bh
    if ring_area <= 0 or np.count_nonzero(light) < 0.60 * ring_area:
        return None

    shape = shape_of(contour)
    area = cv2.contourArea(contour)
    hull = cv2.convexHull(contour)
    hull_area = cv2.contourArea(hull)
    if color == "green" and area < 0.97 * hull_area:
        return None
    if color == "red" and shape == "unknown" and area > 0 and area >= 0.78 * hull_area:
        # At 5–10 source pixels a triangle's corners often lose a pixel.
        # Compare its recovered hull with the minimum enclosing triangle.
        width, height = cv2.minAreaRect(hull)[1]
        tri_area, _ = cv2.minEnclosingTriangle(hull)
        if (
            min(width, height) >= 0.45 * max(width, height)
            and area <= 0.64 * width * height
            and hull_area >= 0.87 * tri_area
            and area >= 0.71 * tri_area
        ):
            shape = "triangle"
    if (color, shape) in TARGETS:
        return box, shape
    return None


def _overlaps(a, b):
    width = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    intersection = width * height
    total = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1])
    return 3 * intersection >= total  # Half-open box IoU >= 0.5


def _local_color_contour(rgb, contour, box):
    """Estimate an object's edge between its ink color and the nearby background colors."""
    x, y, right, bottom = box
    margin = max(6, round(0.55 * max(right - x, bottom - y)))
    left, top = max(0, x - margin), max(0, y - margin)
    patch = rgb[top : bottom + margin, left : right + margin]
    inside = np.zeros(patch.shape[:2], np.uint8)
    cv2.drawContours(inside, [contour], -1, 255, -1, offset=(-left, -top))
    ink = np.median(patch[inside != 0], axis=0).astype(np.float32)
    ring = np.ones(inside.shape, bool)
    ring[
        max(0, y - top - 1) : bottom - top + 1, max(0, x - left - 1) : right - left + 1
    ] = False
    sample = patch[ring][::3]
    if len(sample) < 8:
        return None
    # Quantize only to select the common local background colors. Compare
    # pixels to their unquantized medians, so a neighboring blue tile and a
    # white page can both supply background evidence for a red triangle.
    r, g, b = (sample // 48).astype(np.int32).T
    bins = (r * 6 + g) * 6 + b
    counts = np.bincount(bins)
    patch = patch.astype(np.float32)
    foreground = np.linalg.norm(patch - ink, axis=2)
    background = np.full(foreground.shape, np.inf, np.float32)
    for index in np.argsort(-counts, kind="stable")[:8]:
        if counts[index] < 2:
            break
        color = np.median(sample[bins == index], axis=0).astype(np.float32)
        if np.linalg.norm(color - ink) > 35:
            np.minimum(
                background, np.linalg.norm(patch - color, axis=2), out=background
            )
    if not np.isfinite(background[0, 0]):
        return None
    scale = 3
    affinity = cv2.resize(
        background - foreground, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC
    )
    parts, _ = cv2.findContours(
        (affinity > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    moments = cv2.moments(contour)
    center = (
        (moments["m10"] / moments["m00"] - left) * scale,
        (moments["m01"] / moments["m00"] - top) * scale,
    )
    for part in parts:
        if cv2.pointPolygonTest(part, center, False) < 0:
            continue
        a, b, w, h = cv2.boundingRect(part)
        if min(a, b) == 0 or a + w >= affinity.shape[1] or b + h >= affinity.shape[0]:
            return None
        result = (
            left + round(a / scale),
            top + round(b / scale),
            left + round((a + w) / scale),
            top + round((b + h) / scale),
        )
        return part.astype(np.float32) / scale + np.float32([left, top]), result
    return None


def _same_mark(regions, box, center):
    return any(
        _overlaps(previous, box)
        and (contour is None or cv2.pointPolygonTest(contour, center, False) >= 0)
        for previous, contour in regions
    )


def _dim_recoveries(frame, pixels, detections, outlines):
    known = {color: [] for color in HUES}
    for detection in detections:
        if detection["label"] != "unknown":
            box = detection["bbox_xyxy"]
            known[detection["color"]].append(
                (box, outlines.get((detection["color"], box)))
            )

    seeds = {color: [] for color in HUES}
    for rgb, hsv, _, color, contour, area in _components(
        frame, 24, printed=True, dim=True, pixels=pixels
    ):
        x, y, w, h = cv2.boundingRect(contour)
        box = (x, y, x + w, y + h)
        if min(w, h) < 7 or max(w, h) > 100 or area < 0.23 * w * h:
            continue
        moments = cv2.moments(contour)
        center = (moments["m10"] / moments["m00"], moments["m01"] / moments["m00"])
        if _same_mark(known[color], box, center):
            continue
        core = hsv[round(center[1]), round(center[0])]
        if core[1] < 60 or core[2] > (200 if color == "red" else 80):
            continue
        hull = cv2.convexHull(contour)
        if area < 0.72 * cv2.contourArea(hull):
            continue
        if color == "red" and area < 0.61 * cv2.minEnclosingTriangle(hull)[0]:
            continue
        inside = np.zeros((h, w), np.uint8)
        cv2.drawContours(inside, [contour], -1, 255, -1, offset=(-x, -y))
        hue, sat, value = hsv[y : y + h, x : x + w][inside != 0].T
        if color == "red":
            strict = ((hue <= 5) | (hue >= 170)) & (sat >= 75)
            # Dark burgundy can spill toward magenta under JPEG chroma subsampling.
            # Retain a true red core and require the remaining ink to be burgundy.
            burgundy = (hue >= 160) & (sat >= 75)
            if (
                np.median(value) <= 100
                and strict.mean() >= 0.12
                and burgundy.mean() > 0.55
            ):
                colored = burgundy | strict
            else:
                if strict.mean() < 2 / 3:
                    continue
                colored = strict
        else:
            # Only repair other hues when the ordinary V>=40 cutoff clipped
            # a material part of this object. Its color and shape still have to agree.
            if np.count_nonzero(value < 40) < 0.10 * len(value):
                continue
            low, high = HUES[color][0]
            colored = (low <= hue) & (hue <= high) & (sat >= 70)
        fraction = np.count_nonzero(colored) / len(colored)
        if fraction >= 0.54:
            seeds[color].append((fraction, min(area, 900), box, contour))

    for color, options in seeds.items():
        for _, _, box, seed in sorted(options, key=lambda o: (-o[0], -o[1], o[2]))[:4]:
            fitted = _local_color_contour(rgb, seed, box)
            if fitted is None:
                continue
            contour, new_box = fitted
            if not _overlaps(box, new_box):
                continue
            shape = shape_of(contour)
            hull = cv2.convexHull(contour)
            area = cv2.contourArea(contour)
            hull_area = cv2.contourArea(hull)
            if color == "red" and shape == "unknown" and area > 0:
                width, height = cv2.minAreaRect(hull)[1]
                enclosing, _ = cv2.minEnclosingTriangle(hull)
                if (
                    area >= 0.78 * hull_area
                    and hull_area >= 0.84 * enclosing
                    and area >= 0.73 * enclosing
                    and min(width, height) >= 0.38 * max(width, height)
                    and 0.40 * width * height <= area <= 0.66 * width * height
                ):
                    shape = "triangle"
            if (
                color == "green"
                and len(cv2.approxPolyDP(hull, 0.035 * cv2.arcLength(hull, True), True))
                <= 6
            ):
                continue
            label = TARGETS.get((color, shape))
            if label:
                moments = cv2.moments(contour)
                center = (
                    moments["m10"] / moments["m00"],
                    moments["m01"] / moments["m00"],
                )
                if _same_mark(known[color], new_box, center):
                    continue
                result = {
                    "bbox_xyxy": new_box,
                    "color": color,
                    "shape": shape,
                    "label": label,
                }
                for index, prior in enumerate(detections):
                    if (
                        prior["label"] == "unknown"
                        and prior["color"] == color
                        and _overlaps(prior["bbox_xyxy"], new_box)
                    ):
                        detections[index] = result
                        break
                else:
                    detections.append(result)
                known[color].append((new_box, contour))


def _calibrate_csi_red(hsv):
    """Normalize red ink shifts measured on the Pi's indoor print test."""
    hue, saturation, value = hsv.transpose(2, 0, 1)
    warm_ink = (
        (8 <= hue)
        & (hue <= 11)
        & (90 <= saturation)
        & (saturation <= 160)
        & (value <= 170)
    )
    # Only adjust the red segmentation channels. The RGB source and hence the
    # displayed colors and the local contrast fit remain the camera's own.
    hue[warm_ink] = 5


def _is_muted_pink(hsv, box):
    x, y, right, bottom = box
    if min(right - x, bottom - y) < 12:
        return False
    hue, saturation, value = hsv[y:bottom, x:right].transpose(2, 0, 1)
    red = ((hue <= 11) | (hue >= 163)) & (saturation >= 62) & (value >= 40)
    pink = red & (hue >= 169) & (saturation < 105) & (value >= 80)
    count = np.count_nonzero(red)
    return count > 0 and np.count_nonzero(pink) >= 0.75 * count


def detect(frame, *, calibrate_printed_red=False):
    pixels = _frame_pixels(frame)
    if calibrate_printed_red:
        _calibrate_csi_red(pixels[1])
    outlines = {}
    detections = []
    floor = _proposal_floor(frame)
    seeds = []
    for rgb, hsv, mask, color, contour, area in _components(
        frame, 2, printed=True, pixels=pixels
    ):
        seed = cv2.boundingRect(contour)
        x, y, w, h = seed
        box = (x, y, x + w, y + h)
        primary = area >= floor or (area >= 18 and _small_print(hsv, seed))
        label = "unknown"
        index = None
        if primary:
            shape = shape_of(contour)
            label = TARGETS.get((color, shape), "unknown")
            if label != "unknown" and not _filled_color(
                hsv, mask, color, contour, seed
            ):
                label = "unknown"
            if label != "unknown":
                outlines[(color, box)] = contour
            index = len(detections)
            detections.append(
                {"bbox_xyxy": box, "color": color, "shape": shape, "label": label}
            )
        if label == "unknown" and min(w, h) >= 3 and max(w, h) <= 20:
            seeds.append((color, seed, index))

    if seeds:
        luminance = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        for color, seed, index in _rank_seeds(hsv, luminance, seeds):
            ink = _small_ink(hsv, luminance, color, seed)
            if not ink:
                continue
            box, shape = ink
            label = TARGETS[color, shape]
            if any(
                d["label"] == label and _overlaps(box, d["bbox_xyxy"])
                for d in detections
            ):
                continue
            result = {"bbox_xyxy": box, "color": color, "shape": shape, "label": label}
            if index is None:
                detections.append(result)
            else:
                detections[index] = result
    _dim_recoveries(frame, pixels, detections, outlines)
    if calibrate_printed_red:
        for item in detections:
            if item["label"] == "red_triangle" and _is_muted_pink(
                pixels[1], item["bbox_xyxy"]
            ):
                item["label"] = "unknown"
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
