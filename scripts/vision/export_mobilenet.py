"""Convert the pinned 0-ma/mobilenet-v2-geometric-shapes checkpoint on a laptop.

Use Python 3.10 and install the adjacent requirements-export.txt. From the repo root:

    mkdir -p .local/shape-model
    rev=5c20d0a309849386a4e573bc9c071886190b012d
    for f in config.json preprocessor_config.json model.safetensors; do
        curl -fLsS "https://huggingface.co/0-ma/mobilenet-v2-geometric-shapes/resolve/$rev/$f" -o ".local/shape-model/$f"
    done
    python scripts/vision/export_mobilenet.py .local/shape-model .local/shapes.onnx
    python -m gateway.rover_v1.mobilenet_shapes --model .local/shapes.onnx photo.jpg

The runtime uses requirements-vision.txt. Transfer the verified ONNX file to the Pi
to run inference there. Label semantics are documented in the upstream model card.
"""

import argparse
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
import onnx
import torch
from onnxsim import simplify
from transformers import AutoModelForImageClassification


SOURCE_HASHES = {
    "config.json": "3bbb4dfbc0cbc08d77607cf28e10b6ab6f92c6d548bbf59ba8ba9a3f50d67681",
    "preprocessor_config.json": "04e55bfc37b786196eb030873dd2345ed3dc1b0784729ffa082072b4d871d263",
    "model.safetensors": "d59ceae7a99ffab3030d187f3e02ac39119ad086f6786b05f0ec28500fe85761",
}
EXPECTED_ONNX = "c7d8c24994f9dfc87272b1071afc459bbc1cd87abf04529440906222d338a13d"


class Logits(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, pixel_values):
        return self.model(pixel_values=pixel_values).logits


def export(source, output):
    for name, expected in SOURCE_HASHES.items():
        if hashlib.sha256((source / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"unexpected SHA-256 for {name}")
    torch.set_num_threads(2)
    model = AutoModelForImageClassification.from_pretrained(
        source, local_files_only=True
    )
    wrapped = Logits(model).eval()
    sample = torch.linspace(-1, 1, 3 * 224 * 224).reshape(1, 3, 224, 224)
    with TemporaryDirectory() as scratch, torch.inference_mode():
        raw = Path(scratch) / "raw.onnx"
        torch.onnx.export(
            wrapped,
            sample,
            raw,
            input_names=["rgb"],
            output_names=["logits"],
            opset_version=13,
            do_constant_folding=True,
            dynamo=False,
        )
        simplified, valid = simplify(onnx.load(raw))
        if not valid:
            raise ValueError("ONNX simplification failed")
        onnx.checker.check_model(simplified)
        graph = simplified.SerializeToString()
        if hashlib.sha256(graph).hexdigest() != EXPECTED_ONNX:
            raise ValueError(
                "exported graph differs from the validated artifact; check conversion environment"
            )
        net = cv2.dnn.readNetFromONNX(np.frombuffer(graph, dtype=np.uint8))
        net.setInput(sample.numpy())
        np.testing.assert_allclose(
            net.forward(), wrapped(sample).numpy(), atol=5e-4, rtol=1e-4
        )
    with output.open("xb") as sink:
        sink.write(graph)
    print(f"{EXPECTED_ONNX}  {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="new ONNX file")
    args = parser.parse_args()
    export(args.source, args.output)
