import json
import unittest
from contextlib import contextmanager
from threading import Thread
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw

from gateway.rover_v1 import upload_web
from gateway.rover_v1.interfaces import Frame
from gateway.rover_v1.live_camera import PicameraSource

FRAME_URL = "/api/v1/camera/frame"


@contextmanager
def serving(**options):
    with upload_web.make_server(0, **options) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


class PicameraSourceTests(unittest.TestCase):
    def test_selects_csi_using_picamera2_list_index(self):
        picamera2 = Mock()
        picamera2.global_camera_info.return_value = [
            {"Id": "/base/axi/i2c/imx708", "Num": 1},
            {"Id": "/base/usb/webcam", "Num": 0},
        ]
        module = SimpleNamespace(Picamera2=picamera2)
        with patch.dict("sys.modules", {"picamera2": module}):
            source = PicameraSource()
        self.addCleanup(source.close)

        picamera2.assert_called_once_with(0)


class CameraEndpointTests(unittest.TestCase):
    def test_disabled_camera_returns_unavailable_and_no_preview(self):
        with serving() as url, self.assertRaises(HTTPError) as failure:
            urlopen(url + FRAME_URL, timeout=5)
        self.assertEqual(failure.exception.code, 503)
        self.assertEqual(set(json.load(failure.exception)), {"error"})

    def test_camera_reuses_device_and_shares_geometry_between_preview_and_detections(
        self,
    ):
        rgb = Image.new("RGB", (120, 80), "white")
        draw = ImageDraw.Draw(rgb)
        draw.rectangle((30, 10, 59, 39), fill=(0, 0, 210))
        draw.polygon([(73, 53), (102, 53), (86, 26)], fill=(124, 80, 58))
        opened, closed = [], []

        class Sensor:
            simulated = True

            def __init__(self):
                opened.append(self)
                self.index = 0

            def capture(self):
                self.index += 1
                return Frame(self.index, 120 + self.index, 120, 80, rgb.tobytes())

            def close(self):
                closed.append(self)

        with serving(camera_factory=Sensor) as url:
            self.assertFalse(opened)
            for index in (1, 2):
                with urlopen(url + FRAME_URL, timeout=5) as response:
                    result = json.load(response)
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(
                    (result["source"], result["frame_id"], result["captured_ms"]),
                    ("simulated", index, 120 + index),
                )
                self.assertEqual((result["width"], result["height"]), (120, 80))
                self.assertEqual(
                    [
                        (item["label"], item["bbox_xyxy"])
                        for item in result["detections"]
                        if item["label"] == "blue_square"
                    ],
                    [("blue_square", [30, 10, 60, 40])],
                )
                self.assertEqual(
                    {item["label"] for item in result["detections"]},
                    {"blue_square", "red_triangle"},
                )
                self.assertTrue(result["preview"].startswith("data:image/jpeg;base64,"))
            with self.assertRaises(HTTPError) as failure:
                urlopen(
                    Request(url + FRAME_URL, headers={"Sec-Fetch-Site": "cross-site"}),
                    timeout=5,
                )
            self.assertEqual(failure.exception.code, 403)
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened, closed)

    def test_failed_capture_and_cleanup_return_json_then_reopen(self):
        closed = []

        class Sensor:
            simulated = True

            def capture(self):
                raise OSError("device disconnected")

            def close(self):
                closed.append(self)
                raise RuntimeError("device already released")

        with serving(camera_factory=Sensor) as url:
            for expected in (1, 2):
                with self.assertRaises(HTTPError) as failure:
                    urlopen(url + FRAME_URL, timeout=5)
                self.assertEqual(failure.exception.code, 503)
                self.assertEqual(set(json.load(failure.exception)), {"error"})
                self.assertEqual(len(closed), expected)
