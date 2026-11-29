"""Perception adapters for the search targets (IF-10/IF-11 extension).

- Geometric symbols (green_circle, red_triangle, blue_square): OpenCV colour
  masks + contours -> `ShapeFeatures` -> `classify_shape` (pure, testable).
- Bottles: a *pretrained* object detector run through OpenCV DNN. The class
  index of "bottle" and the id offset come from the deployed model's own label
  file / manifest; nothing is hardcoded or guessed.

Both produce `Detection`s; the mission only trusts several fresh frames.
`confidence` from the symbol path is a geometric match score, not a
probability or accuracy. cv2/numpy are imported lazily so the core stays
hardware- and dependency-free. Status: the pure parts are unit-tested; the
cv2/numpy code paths and the real model have NOT been executed in this repo yet.
"""
import math
import time
from dataclasses import dataclass

from .interfaces import Detection

SYMBOLS = {("green", "circle"): "green_circle", ("red", "triangle"): "red_triangle",
           ("blue", "square"): "blue_square"}


class ModelMetadataError(ValueError):
    pass


@dataclass(frozen=True)
class ShapeFeatures:
    area_px: float
    perimeter_px: float
    vertices: int              # from approxPolyDP
    aspect: float              # bbox width / height
    hue_deg: float             # 0..360
    saturation: float          # 0..1
    value: float               # 0..1
    bbox_xyxy: tuple


def colour_name(f, min_saturation=0.45, min_value=0.25):
    if f.saturation < min_saturation or f.value < min_value:
        return "none"
    h = f.hue_deg % 360
    if h < 15 or h >= 345:
        return "red"
    if 75 <= h < 165:
        return "green"
    if 195 <= h < 255:
        return "blue"
    return "other"


def shape_name(f):
    if f.area_px <= 0 or f.perimeter_px <= 0:
        return "none"
    circularity = 4 * math.pi * f.area_px / (f.perimeter_px ** 2)
    if f.vertices == 3:
        return "triangle"
    if f.vertices == 4 and 0.8 <= f.aspect <= 1.25:
        return "square"
    if f.vertices >= 7 and circularity >= 0.8:
        return "circle"
    return "other"


def classify_shape(f, min_area_px=400):
    """-> (label, score). Wrong colour+shape combinations are 'unknown', never a target."""
    if f.area_px < min_area_px:
        return "unknown", 0.0
    colour, shape = colour_name(f), shape_name(f)
    label = SYMBOLS.get((colour, shape), "unknown")
    if label == "unknown":
        return label, 0.0
    size = min(1.0, f.area_px / (min_area_px * 8))
    return label, round(0.6 + 0.35 * size * min(1.0, f.saturation / 0.8), 3)


class OpenCvSymbolDetector:
    """Frame (RGB888) -> symbol Detections. Requires cv2 + numpy (not executed in CI yet)."""

    def __init__(self, cv2, np, *, min_area_px=400, clock=time.monotonic):
        self.cv2, self.np, self.min_area_px, self.clock = cv2, np, min_area_px, clock

    # OpenCV HSV: hue 0..179 (x2 = degrees), s/v 0..255. One mask per colour so red, which
    # wraps around hue 0, is never averaged into a different hue. Thresholds need calibration.
    RANGES = {"red": (((0, 115, 64), (7, 255, 255)), ((173, 115, 64), (179, 255, 255))),
              "green": (((38, 115, 64), (82, 255, 255)),),
              "blue": (((98, 115, 64), (127, 255, 255)),)}
    NOMINAL_HUE = {"red": 0.0, "green": 120.0, "blue": 225.0}

    def features(self, frame):
        cv2, np = self.cv2, self.np
        rgb = np.frombuffer(frame.rgb888, dtype=np.uint8).reshape(frame.height, frame.width, 3)
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        out = []
        for colour, ranges in self.RANGES.items():
            mask = None
            for lo, hi in ranges:
                m = cv2.inRange(hsv, lo, hi)
                mask = m if mask is None else cv2.bitwise_or(mask, m)
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in contours:
                area = float(cv2.contourArea(c))
                if area < self.min_area_px:
                    continue
                perimeter = float(cv2.arcLength(c, True))
                approx = cv2.approxPolyDP(c, 0.03 * perimeter, True)
                x, y, w, h = cv2.boundingRect(c)
                roi = np.zeros(mask.shape, np.uint8)
                cv2.drawContours(roi, [c], -1, 255, -1)
                _, ss, vv, _ = cv2.mean(hsv, mask=roi)
                out.append(ShapeFeatures(area, perimeter, len(approx), w / max(h, 1), self.NOMINAL_HUE[colour],
                                         ss / 255.0, vv / 255.0, (x, y, x + w, y + h)))
        return out

    def __call__(self, frame):
        start = self.clock()
        feats = self.features(frame)
        ms = (self.clock() - start) * 1000.0
        dets = []
        for f in feats:
            label, score = classify_shape(f, self.min_area_px)
            dets.append(Detection(frame.frame_id, label, score, f.bbox_xyxy, round(ms, 2), label != "unknown"))
        return tuple(dets)


class PretrainedBottleDetector:
    """SSD-style detector output [1, 1, N, 7] = (image, class_id, score, x1, y1, x2, y2 normalised).

    `labels`: the model's label list in file order; `label_offset`: how class_id maps to
    that list (from the model manifest, e.g. 1 when id 0 is background). Both required.
    """

    def __init__(self, net, labels, *, label_offset, make_blob, score_threshold=0.5,
                 target_label="bottle", clock=time.monotonic):
        labels = list(labels)
        if target_label not in labels:
            raise ModelMetadataError(f"label_file_has_no_{target_label}")
        if not isinstance(label_offset, int):
            raise ModelMetadataError("label_offset_must_come_from_model_manifest")
        self.net, self.labels, self.offset = net, labels, label_offset
        self.make_blob, self.threshold, self.target, self.clock = make_blob, score_threshold, target_label, clock

    def __call__(self, frame):
        start = self.clock()
        self.net.setInput(self.make_blob(frame))
        out = self.net.forward()
        ms = round((self.clock() - start) * 1000.0, 2)
        dets = []
        for row in out[0][0]:
            class_id, score = int(row[1]), float(row[2])
            idx = class_id - self.offset
            if not 0 <= idx < len(self.labels) or self.labels[idx] != self.target or score < self.threshold:
                continue
            x1, y1, x2, y2 = (min(1.0, max(0.0, float(v))) for v in row[3:7])
            box = (int(x1 * frame.width), int(y1 * frame.height), int(x2 * frame.width), int(y2 * frame.height))
            dets.append(Detection(frame.frame_id, self.target, round(score, 3), box, ms, True))
        return tuple(dets)


def load_bottle_detector(model_path, config_path, labels_path, *, label_offset, input_size, cv2, np,
                         mean=None, scale=None, swap_rb=None, score_threshold=0.5):
    """Load a pretrained detector with OpenCV DNN. Preprocessing values must come from the
    model's documentation/manifest (no defaults are invented here). Not executed in CI."""
    for name, v in (("mean", mean), ("scale", scale), ("swap_rb", swap_rb)):
        if v is None:
            raise ModelMetadataError(f"{name}_must_come_from_model_manifest")
    with open(labels_path, encoding="utf-8") as fh:
        labels = [line.strip() for line in fh if line.strip()]
    net = cv2.dnn.readNet(str(model_path), str(config_path))

    def make_blob(frame):
        rgb = np.frombuffer(frame.rgb888, dtype=np.uint8).reshape(frame.height, frame.width, 3)
        return cv2.dnn.blobFromImage(rgb, scale, tuple(input_size), mean, swapRB=swap_rb, crop=False)

    return PretrainedBottleDetector(net, labels, label_offset=label_offset, make_blob=make_blob,
                                    score_threshold=score_threshold)


class CombinedDetector:
    """Runs every configured detector on the same frame (symbols + bottles)."""

    def __init__(self, *detectors):
        self.detectors = detectors

    def __call__(self, frame):
        return tuple(d for det in self.detectors for d in det(frame))
