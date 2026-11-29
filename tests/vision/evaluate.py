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


def match_boxes(actual, predicted):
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

    for i in range(len(actual)):
        assign(i, set())
    return owners


def prediction_rows(truth, predictions):
    by_file = {row["file"]: row["objects"] for row in predictions}
    if (
        len(by_file) != len(predictions)
        or len(by_file) != len(truth)
        or by_file.keys() != {row["file"] for row in truth}
    ):
        raise ValueError("prediction files must match the manifest")
    return by_file


def match_frame(actual, predicted):
    matched_truth, false_predictions = set(), set()
    for label in TARGETS.values():
        a = [i for i, obj in enumerate(actual) if obj["label"] == label]
        b = [j for j, obj in enumerate(predicted) if obj["label"] == label]
        owners = match_boxes(
            [actual[i]["bbox_xyxy"] for i in a], [predicted[j]["bbox_xyxy"] for j in b]
        )
        matched_truth.update(a[i] for i in owners.values())
        false_predictions.update(b[j] for j in range(len(b)) if j not in owners)
    return matched_truth, false_predictions


def score(truth, predictions):
    counts = {label: {"tp": 0, "fp": 0, "fn": 0} for label in TARGETS.values()}
    by_file = prediction_rows(truth, predictions)
    for row in truth:
        predicted = by_file[row["file"]]
        matched, false = match_frame(row["objects"], predicted)
        for i, obj in enumerate(row["objects"]):
            if obj["label"] in counts:
                counts[obj["label"]]["tp" if i in matched else "fn"] += 1
        for j in false:
            counts[predicted[j]["label"]]["fp"] += 1
    return counts


def compare(truth, before, after):
    """Paired object-level counts; indices refer to each file's object list."""
    old, new = prediction_rows(truth, before), prediction_rows(truth, after)
    subsets = {
        group: {"targets": 0, "before": 0, "after": 0, "gained": 0, "lost": 0}
        for group in ("all", "small", "tilted")
    }
    changes = {}
    for row in truth:
        file, actual = row["file"], row["objects"]
        a, false_a = match_frame(actual, old[file])
        b, false_b = match_frame(actual, new[file])
        if a != b or false_a or false_b:
            changes[file] = {
                "gained": sorted(b - a),
                "lost": sorted(a - b),
                "false_before": sorted(false_a),
                "false_after": sorted(false_b),
            }
        for i, obj in enumerate(actual):
            if obj["label"] not in TARGETS.values():
                continue
            for group, counts in subsets.items():
                if group != "all":
                    if not isinstance(obj.get(group), bool):
                        raise ValueError(f"{file} object {i} requires boolean {group}")
                    if not obj[group]:
                        continue
                counts["targets"] += 1
                counts["before"] += i in a
                counts["after"] += i in b
                counts["gained"] += i in b and i not in a
                counts["lost"] += i in a and i not in b
    return {
        "by_subset": subsets,
        "changes": changes,
        "before": score(truth, before),
        "after": score(truth, after),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--model", type=Path, help="path to the exported geometric MobileNet ONNX"
    )
    mode.add_argument("--predictions", type=Path, help="score existing predictions")
    mode.add_argument(
        "--compare",
        nargs=2,
        type=Path,
        metavar=("BEFORE", "AFTER"),
        help="compare two saved replays on a manifest with small and tilted flags",
    )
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
    if args.compare:
        print(
            json.dumps(
                compare(truth, *(json.loads(p.read_text()) for p in args.compare)),
                indent=2,
            )
        )
        return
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
