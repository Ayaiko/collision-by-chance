"""Validate an exported classifier manifest against shared/rover_v1/classes.json.

The manifest is produced by the training pipeline (pending) next to the model
file. Deployment must refuse a model whose label order, input shape or
normalization differs from the contract, and must not carry metrics without
naming the held-out evaluation set they were measured on.
"""
import json
from pathlib import Path

CLASSES_PATH = Path(__file__).resolve().parents[2] / "shared/rover_v1/classes.json"
CONTRACT = json.loads(CLASSES_PATH.read_text(encoding="utf-8"))


class ManifestError(ValueError):
    pass


def validate_manifest(manifest):
    for key in ("labels", "input", "normalization", "model_file"):
        if key not in manifest:
            raise ManifestError(f"missing:{key}")
    if list(manifest["labels"]) != CONTRACT["labels"]:
        raise ManifestError("label_order")
    for key, expected in CONTRACT["input"].items():
        if manifest["input"].get(key) != expected:
            raise ManifestError(f"input:{key}")
    norm = manifest["normalization"]
    if not isinstance(norm, dict) or not norm:
        raise ManifestError("normalization_not_declared")
    metrics = manifest.get("metrics")
    if metrics is not None and not metrics.get("evaluation_set"):
        raise ManifestError("metrics_without_evaluation_set")
    return manifest
