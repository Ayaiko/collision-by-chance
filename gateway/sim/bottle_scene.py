"""A front-facing RGB camera in the optional bottle-search scene."""

import math
import struct
import zlib
from dataclasses import dataclass

from model import Rover

IMAGE_WIDTH, IMAGE_HEIGHT = 160, 100
FOCAL_PX, CAMERA_HEIGHT_M = 105, 0.25
BOTTLE_HEIGHT_M = 0.40


@dataclass(frozen=True)
class Object:
    x: float
    y: float
    radius: float
    height: float
    kind: str
    color: tuple


OBJECTS = (
    Object(3.35, 1.86, 0.10, BOTTLE_HEIGHT_M, "bottle", (219, 45, 42)),
    Object(3.40, 0.78, 0.10, BOTTLE_HEIGHT_M, "bottle", (57, 102, 216)),
    Object(2.70, 2.61, 0.20, 0.31, "box", (208, 59, 49)),
)


class BottleRover(Rover):
    def __init__(self, now, objects=OBJECTS):
        self.objects = tuple(objects)
        super().__init__(now)
        self.scenario["crate"] = False
        self.sample(now, force=True)

    def solid_circles(self):
        return super().solid_circles() + tuple((o.x, o.y, o.radius) for o in self.objects)

    def snapshot(self, now):
        view = super().snapshot(now)
        view["objects"] = [(o.x, o.y, o.radius, o.kind, list(o.color)) for o in self.objects]
        return view

    def frame_source(self):
        return (self.x, self.y, self.heading, self.objects)


def render(x, y, heading, objects):
    width, height = IMAGE_WIDTH, IMAGE_HEIGHT
    horizon = height // 2
    pixels = bytearray(bytes((72, 85, 98)) * width * horizon +
                       bytes((104, 112, 115)) * width * (height - horizon))
    dx, dy = math.cos(heading), math.sin(heading)
    projected = []
    for obj in objects:
        vx, vy = obj.x - x, obj.y - y
        depth = vx * dx + vy * dy
        if depth <= 0.08:
            continue
        lateral = -vx * dy + vy * dx
        center = width / 2 + FOCAL_PX * lateral / depth
        bottom = horizon + FOCAL_PX * CAMERA_HEIGHT_M / depth
        top = bottom - FOCAL_PX * obj.height / depth
        half = FOCAL_PX * obj.radius / depth
        projected.append((depth, center, top, bottom, half, obj))
    for _, center, top, bottom, half, obj in sorted(projected, key=lambda row: -row[0]):
        for row in range(max(0, math.ceil(top)), min(height, math.ceil(bottom))):
            fraction = (row - top) / (bottom - top)
            shoulder = min(1.0, max(0.40, 0.40 + 5 * (fraction - 0.23)))
            section = half * (shoulder if obj.kind == "bottle" else 1)
            start = max(0, math.ceil(center - section))
            end = min(width, math.ceil(center + section))
            if end > start:
                index = (row * width + start) * 3
                pixels[index:index + (end - start) * 3] = bytes(obj.color) * (end - start)
    return bytes(pixels)


def as_png(rgb):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data)))

    stride = IMAGE_WIDTH * 3
    scanlines = b"".join(b"\x00" + rgb[i:i + stride] for i in range(0, len(rgb), stride))
    header = struct.pack(">IIBBBBB", IMAGE_WIDTH, IMAGE_HEIGHT, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
            chunk(b"IDAT", zlib.compress(scanlines)) + chunk(b"IEND", b""))
