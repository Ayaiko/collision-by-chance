"""Run with PYTHONPATH=. and a replay manifest, or score predictions saved by another backend."""

import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import cv2
import numpy as np

from gateway.rover_v1.color_shapes import TARGETS, detect, read_bgr
from gateway.rover_v1.interfaces import Frame


def iou(a, b):
    width = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    intersection = width * height
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return intersection / (area_a + area_b - intersection)


def match_count(actual, predicted):
    # Augment a matching so that a prediction fitting two boxes can be reassigned.
    neighbors = [
        [j for j, b in enumerate(predicted) if iou(a, b) >= 0.5] for a in actual
    ]
    owners = {}

    def assign(i, visited):
        for j in neighbors[i]:
            if j in visited:
                continue
            visited.add(j)
            if j not in owners or assign(owners[j], visited):
                owners[j] = i
                return True
        return False

    return sum(assign(i, set()) for i in range(len(actual)))


def score(truth, predictions):
    counts = {label: dict(tp=0, fp=0, fn=0) for label in TARGETS.values()}
    by_file = {row["file"]: row["objects"] for row in predictions}
    if (
        len(by_file) != len(predictions)
        or len(by_file) != len(truth)
        or by_file.keys() != {row["file"] for row in truth}
    ):
        raise ValueError("prediction files must match the manifest")
    for row in truth:
        for label, count in counts.items():
            actual = [o["bbox_xyxy"] for o in row["objects"] if o["label"] == label]
            predicted = [
                o["bbox_xyxy"] for o in by_file[row["file"]] if o["label"] == label
            ]
            matches = match_count(actual, predicted)
            count["tp"] += matches
            count["fp"] += len(predicted) - matches
            count["fn"] += len(actual) - matches
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--model", type=Path, help="path to the exported geometric MobileNet ONNX"
    )
    mode.add_argument("--predictions", type=Path, help="score existing predictions")
    parser.add_argument(
        "--save", type=Path, help="write per-image results and processing times"
    )
    parser.add_argument(
        "--min-score", type=float, default=0, help="MobileNet shape score cutoff"
    )
    args = parser.parse_args()
    if not 0 <= args.min_score <= 1 or (args.min_score and not args.model):
        parser.error("--min-score requires --model and a value between 0 and 1")
    cv2.setNumThreads(2)
    cv2.ocl.setUseOpenCL(False)
    predictor = detect
    if args.model:
        from gateway.rover_v1 import mobilenet_shapes

        classifier = mobilenet_shapes.load_model(args.model)

        def predictor(frame):
            return mobilenet_shapes.detect(frame, classifier, min_score=args.min_score)

    truth = json.loads(args.manifest.read_text())
    times = []
    if args.predictions:
        predictions = json.loads(args.predictions.read_text())
    else:
        predictions = []
        for i, row in enumerate(truth):
            bgr = read_bgr(args.manifest.parent / row["file"])
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            frame = Frame(i, 0, rgb.shape[1], rgb.shape[0], rgb.tobytes())
            start = perf_counter()
            objects = predictor(frame)
            times.append(1000 * (perf_counter() - start))
            predictions.append(
                {
                    "file": row["file"],
                    "objects": objects,
                    "processing_ms": round(times[-1], 3),
                }
            )
        if args.save:
            args.save.write_text(json.dumps(predictions, indent=2))
    report = {"images": len(truth), "by_label": score(truth, predictions)}
    if times:
        report.update(
            median_ms=round(median(times), 2), p95_ms=round(np.percentile(times, 95), 2)
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
