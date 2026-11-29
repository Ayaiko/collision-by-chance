"""Loopback web UI for uploaded photos and optional Raspberry Pi CSI preview."""

import argparse
import base64
import json
import logging
import platform
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore, Lock
from time import monotonic_ns, perf_counter
from urllib.parse import parse_qs, urlsplit

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from .color_shapes import detect
from .interfaces import Frame

STATIC = Path(__file__).with_name("vision_web")
FIXTURES = Path(__file__).resolve().parents[2] / "tests/vision/fixtures"
ASSETS = {
    "/": (STATIC / "index.html", "text/html; charset=utf-8"),
    "/camera": (STATIC / "index.html", "text/html; charset=utf-8"),
    "/style.css": (STATIC / "style.css", "text/css; charset=utf-8"),
    "/app.js": (STATIC / "app.js", "text/javascript; charset=utf-8"),
    "/samples/credits": (STATIC / "credits.txt", "text/plain; charset=utf-8"),
    "/samples/board.jpg": (
        FIXTURES / "online/images/07_2PppjyPz1MASvlmf41JE.jpg",
        "image/jpeg",
    ),
    "/samples/square.jpg": (
        FIXTURES / "small-tilted-2/source-detail/images/commons-35597024.jpg",
        "image/jpeg",
    ),
    "/samples/trail.jpg": (
        FIXTURES / "small-tilted/images/commons-118164025.jpg",
        "image/jpeg",
    ),
}
MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 32_000_000


class PhotoTooLarge(ValueError):
    pass


def engine_host():
    model_path = Path("/proc/device-tree/model")
    if model_path.is_file():
        model = model_path.read_bytes().rstrip(b"\0").decode(errors="replace")
        if model.startswith("Raspberry Pi"):
            return model.partition(" Model ")[0]
    return "Mac" if platform.system() == "Darwin" else platform.system()


def analyze(raw, size):
    with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as im:
        if im.width * im.height > MAX_PIXELS:
            raise PhotoTooLarge
        # Interpolation must not mix a PNG transparent color key into visible pixels.
        raster = im.convert("RGBA") if "transparency" in im.info else im
        raster.thumbnail((size, size), Image.Resampling.LANCZOS)
        upright = ImageOps.exif_transpose(raster)
        if upright.mode.startswith("I;16"):
            upright = Image.fromarray((np.asarray(upright) // 257).astype(np.uint8))
        if upright.has_transparency_data:
            rgba = upright.convert("RGBA")
            rgb = Image.new("RGB", rgba.size, "white")
            rgb.paste(rgba, mask=rgba.getchannel("A"))
        else:
            rgb = upright.convert("RGB")
    frame = Frame(1, monotonic_ns() // 1_000_000, rgb.width, rgb.height, rgb.tobytes())
    return analyze_frame(frame, rgb)


def analyze_frame(frame, rgb, *, calibrate_printed_red=False):
    start = perf_counter()
    objects = detect(frame, calibrate_printed_red=calibrate_printed_red)
    elapsed = (perf_counter() - start) * 1000
    preview = BytesIO()
    rgb.save(preview, format="JPEG", quality=90)
    return {
        "engine_host": engine_host(),
        "width": rgb.width,
        "height": rgb.height,
        "processing_ms": round(elapsed, 2),
        "detections": [obj for obj in objects if obj["label"] != "unknown"],
        "preview": "data:image/jpeg;base64,"
        + base64.b64encode(preview.getvalue()).decode("ascii"),
    }


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def reply(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def json_reply(self, status, obj):
        self.reply(
            status,
            "application/json; charset=utf-8",
            json.dumps(obj, ensure_ascii=False).encode(),
        )

    def same_origin(self):
        host = self.headers.get("Host")
        return re.fullmatch(
            r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?", host or ""
        ) and self.headers.get("Origin") in (None, f"http://{host}")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/v1/camera/frame":
            self.serve_camera_frame()
            return
        asset = ASSETS.get(path)
        if not asset or not asset[0].is_file():
            self.send_error(404)
            return
        path, content_type = asset
        self.reply(200, content_type, path.read_bytes())

    def serve_camera_frame(self):
        if not self.same_origin() or self.headers.get("Sec-Fetch-Site") in (
            "cross-site",
            "same-site",
        ):
            self.json_reply(403, {"error": "กรุณาเปิดหน้ากล้องจากเว็บทดสอบโดยตรง"})
            return
        if self.server.camera_factory is None:
            self.json_reply(503, {"error": "เซิร์ฟเวอร์ยังไม่ได้เปิดโหมดกล้อง"})
            return
        if not self.server.camera_lock.acquire(blocking=False):
            self.json_reply(503, {"error": "กล้องกำลังส่งภาพ กรุณาลองอีกครั้ง"})
            return
        try:
            try:
                result = self.server.camera_frame()
            except (ImportError, OSError, RuntimeError, ValueError, cv2.error) as exc:
                self.log_error("CSI preview unavailable: %s", exc)
                self.server.close_camera()
                self.json_reply(
                    503,
                    {"error": "ยังอ่านภาพจากกล้อง Pi ไม่ได้ ตรวจการเชื่อมต่อหรือรอแล้วลองอีกครั้ง"},
                )
                return
            self.json_reply(200, result)
        except (TimeoutError, BrokenPipeError, ConnectionResetError):
            pass
        finally:
            self.server.camera_lock.release()

    def do_POST(self):
        request = urlsplit(self.path)
        if request.path != "/api/v1/detect":
            self.send_error(404)
            return
        if not self.same_origin():
            self.json_reply(403, {"error": "กรุณาเปิดหน้าทดสอบจากเครื่องที่รันเว็บ"})
            return
        selected = parse_qs(request.query, keep_blank_values=True).get("size", ["1280"])
        if selected not in (["480"], ["1280"]):
            self.json_reply(400, {"error": "เลือกความละเอียด 480 หรือ 1280 พิกเซล"})
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = 0
        if not 0 < length <= MAX_BYTES:
            self.json_reply(
                413 if length > MAX_BYTES else 400,
                {"error": "เลือกไฟล์ภาพขนาดไม่เกิน 12 MiB"},
            )
            return
        if not self.server.slots.acquire(blocking=False):
            self.json_reply(503, {"error": "กำลังประมวลผลภาพอื่น กรุณาลองอีกครั้ง"})
            return
        try:
            raw = self.rfile.read(length)
            if len(raw) != length:
                self.json_reply(400, {"error": "ได้รับรูปไม่ครบ กรุณาเลือกไฟล์อีกครั้ง"})
                return
            try:
                result = analyze(raw, int(selected[0]))
            except (PhotoTooLarge, Image.DecompressionBombError):
                self.json_reply(
                    413, {"error": "ความละเอียดเกิน 32 ล้านพิกเซล กรุณาย่อภาพก่อน"}
                )
                return
            except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
                self.json_reply(
                    400, {"error": "อ่านรูปไม่ได้ กรุณาเลือกไฟล์ JPG, PNG หรือ WebP ที่สมบูรณ์"}
                )
                return
            self.json_reply(200, result)
        except (TimeoutError, BrokenPipeError, ConnectionResetError):
            pass
        finally:
            self.server.slots.release()


class VisionServer(ThreadingHTTPServer):
    def __init__(self, port, camera_factory):
        super().__init__(("127.0.0.1", port), Handler)
        self.slots = BoundedSemaphore(2)
        self.camera_lock = Lock()
        self.camera_factory = camera_factory
        self.camera = None

    def camera_frame(self):
        if self.camera is None:
            self.camera = self.camera_factory()
        frame = self.camera.capture()
        rgb = Image.frombytes("RGB", (frame.width, frame.height), frame.rgb888)
        return {
            **analyze_frame(frame, rgb, calibrate_printed_red=True),
            "source": "simulated" if self.camera.simulated else "csi",
            "frame_id": frame.frame_id,
            "captured_ms": frame.captured_ms,
        }

    def close_camera(self):
        camera, self.camera = self.camera, None
        if camera is not None:
            try:
                camera.close()
            except (OSError, RuntimeError) as exc:
                logging.getLogger(__name__).warning(
                    "Could not release CSI camera: %s", exc
                )

    def server_close(self):
        super().server_close()
        with self.camera_lock:
            self.close_camera()


def make_server(port, *, camera_factory=None):
    return VisionServer(port, camera_factory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--camera", action="store_true", help="enable Raspberry Pi CSI preview"
    )
    args = parser.parse_args()
    from .live_camera import PicameraSource

    cv2.setNumThreads(2)
    cv2.ocl.setUseOpenCL(False)
    with make_server(
        args.port, camera_factory=PicameraSource if args.camera else None
    ) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
