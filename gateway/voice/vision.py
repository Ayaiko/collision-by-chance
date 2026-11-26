"""Find the visible red-bottle silhouette in a synthetic RGB camera frame."""

from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class Target:
    horizontal_offset: float
    height_px: int


def red_bottles(ppm):
    magic, dimensions, maximum, rgb = ppm.split(b"\n", 3)
    width, height = map(int, dimensions.split())
    if (magic != b"P6" or maximum != b"255" or not 0 < width <= 640
            or not 0 < height <= 480 or len(rgb) != width * height * 3):
        raise ValueError("invalid RGB camera frame")
    red = {pixel for pixel, (r, g, b) in enumerate(zip(rgb[::3], rgb[1::3], rgb[2::3]))
           if r >= 140 and r >= 1.7 * g and r >= 1.7 * b}
    targets = []
    while red:
        pending = [red.pop()]
        component = []
        while pending:
            pixel = pending.pop()
            component.append(pixel)
            x, y = pixel % width, pixel // width
            neighbors = (pixel - 1 if x else -1, pixel + 1 if x + 1 < width else -1,
                         pixel - width if y else -1, pixel + width if y + 1 < height else -1)
            for neighbor in neighbors:
                if neighbor in red:
                    red.remove(neighbor)
                    pending.append(neighbor)
        xs = [p % width for p in component]
        rows = Counter(p // width for p in component)
        low, high = min(rows), max(rows)
        h = high - low + 1
        body = max(rows.values())
        if h < 12 or body < 5 or not 1.55 <= h / body <= 3.5:
            continue
        if low <= 0 or high >= height - 1 or min(xs) <= 0 or max(xs) >= width - 1:
            continue
        neck = max(rows[y] for y in range(low, low + max(1, h // 5)))
        if 0.22 <= neck / body <= 0.68:
            targets.append(Target(((min(xs) + max(xs)) / 2 - width / 2) / (width / 2), h))
    return targets
