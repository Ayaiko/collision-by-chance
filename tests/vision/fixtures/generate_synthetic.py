"""Generate the frozen procedural evaluation scenes independently of all inference code."""

import argparse
import json
import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 640, 384
SEED = 17042025
PALETTE = {
    "red": [(202, 40, 38), (172, 28, 38), (227, 64, 58)],
    "green": [(43, 149, 69), (37, 128, 49), (78, 161, 59)],
    "blue": [(33, 95, 172), (41, 71, 152), (49, 124, 191)],
}
TARGETS = ["green_circle", "red_triangle", "blue_square"]
DECOYS = [
    "red_circle",
    "blue_triangle",
    "green_square",
    "blue_circle",
    "green_triangle",
    "red_square",
]
POSITIONS = [(136, 117), (319, 241), (510, 163)]
PROFILES = ["clear", "small", "dim", "oblique", "motion_blur", "warm_shadow"]


def outline(shape):
    if shape == "circle":
        return [
            (math.cos(a), math.sin(a))
            for a in np.linspace(0, 2 * math.pi, 100, endpoint=False)
        ]
    if shape == "triangle":
        return [(0, -1), (0.96, 0.72), (-0.96, 0.72)]
    return [(-0.82, -0.82), (0.82, -0.82), (0.82, 0.82), (-0.82, 0.82)]


def render(output, i, symbols, profile, rng):
    scale = 2
    base = [(179, 178, 170), (164, 137, 108), (204, 202, 192), (133, 147, 153)][i % 4]
    im = Image.new("RGB", (W * scale, H * scale), base)
    draw = ImageDraw.Draw(im)
    for _ in range(60):
        x, y = rng.integers([0, 0], [W, H])
        delta = int(rng.integers(-19, 18))
        tone = tuple(max(0, min(255, c + delta)) for c in base)
        draw.line(
            (
                x * scale,
                y * scale,
                (x + int(rng.integers(12, 145))) * scale,
                (y + int(rng.integers(-4, 4))) * scale,
            ),
            fill=tone,
            width=int(rng.integers(1, 5)),
        )
    objs = []
    for j, symbol in enumerate(symbols):
        color, shape = symbol.split("_")
        cx, cy = (
            POSITIONS[j]
            if len(symbols) > 1
            else (int(rng.integers(95, 545)), int(rng.integers(92, 292)))
        )
        size = 20 if profile == "small" else int(rng.integers(32, 64))
        theta = math.radians(rng.uniform(-15, 15))

        def warp(x, y):
            z = 1 + (0.14 * x if profile == "oblique" else 0.015 * y)
            u = 0.69 * x + 0.16 * y if profile == "oblique" else x
            return (
                round(
                    scale
                    * (cx + size * (u * math.cos(theta) - y * math.sin(theta)) / z)
                ),
                round(
                    scale
                    * (cy + size * (u * math.sin(theta) + y * math.cos(theta)) / z)
                ),
            )

        if i % 3 != 2:
            draw.polygon(
                [
                    warp(x, y)
                    for x, y in [(-1.36, -1.4), (1.36, -1.4), (1.36, 1.4), (-1.36, 1.4)]
                ],
                fill=(234, 232, 218),
            )
        poly = [warp(x, y) for x, y in outline(shape)]
        draw.polygon(poly, fill=PALETTE[color][i % 3])
        xx, yy = zip(*poly)
        objs.append(
            {
                "label": symbol if symbol in TARGETS else "unknown",
                "bbox_xyxy": [
                    min(xx) // scale,
                    min(yy) // scale,
                    max(xx) // scale + 1,
                    max(yy) // scale + 1,
                ],
            }
        )
    im = im.resize((W, H), Image.Resampling.LANCZOS)
    if profile == "motion_blur":
        im = im.filter(ImageFilter.GaussianBlur(2))
    rgb = np.asarray(im).astype(np.float32)
    lighting = (0.91 + 0.1 * np.linspace(0, 1, W))[None, :, None]
    rgb *= lighting
    if profile == "dim":
        rgb *= 0.44
    if profile == "warm_shadow":
        rgb *= np.array([1, 0.86, 0.73])
        rgb *= (0.52 + 0.48 * np.linspace(0, 1, W))[None, :, None]
    rgb += rng.normal(0, 2.2, (H, W, 1))
    path = f"synthetic/{i:03d}_{profile}.jpg"
    Image.fromarray(np.clip(rgb, 0, 255).astype("uint8")).save(
        output / path, quality=88
    )
    return {"file": path, "objects": objs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="new directory for images and manifest"
    )
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=False)
    (output / "synthetic").mkdir()
    scenes = [([s], p) for s in TARGETS for p in PROFILES]
    scenes += [([s], p) for s in DECOYS for p in ["clear", "oblique"]]
    scenes += [([], p) for p in PROFILES]
    scenes += [(TARGETS, p) for p in ["clear", "small", "oblique"]]
    scenes += [
        ([TARGETS[i % 3], DECOYS[i], TARGETS[(i + 1) % 3]], PROFILES[i])
        for i in range(6)
    ]
    rng = np.random.default_rng(SEED)
    rows = [render(output, i, s, p, rng) for i, (s, p) in enumerate(scenes)]
    (output / "manifest.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
