import json
import unittest
from io import BytesIO
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw

from gateway.rover_v1 import upload_web


class UploadWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = upload_web.make_server(0)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        cls.worker = Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join()

    def post(self, raw, size=1280, **headers):
        return urlopen(
            Request(
                f"{self.url}/api/v1/detect?size={size}",
                data=raw,
                headers={"Content-Type": "application/octet-stream", **headers},
            ),
            timeout=10,
        )

    def test_uploaded_file_runs_real_detector_with_pixel_boxes(self):
        im = Image.new("RGBA", (120, 80), (0, 0, 220, 0))
        ImageDraw.Draw(im).rectangle((30, 10, 59, 39), fill=(0, 0, 190, 255))
        stream = BytesIO()
        im.save(stream, "PNG")
        with self.post(stream.getvalue()) as response:
            result = json.load(response)
        self.assertEqual([result["width"], result["height"]], [120, 80])
        self.assertEqual(
            [(o["label"], o["bbox_xyxy"]) for o in result["detections"]],
            [("blue_square", [30, 10, 60, 40])],
        )
        self.assertTrue(result["preview"].startswith("data:image/jpeg;base64,"))
        self.assertGreaterEqual(result["processing_ms"], 0)

    def test_orientation_resize_and_empty_result(self):
        image = Image.new("RGB", (1000, 500), "white")
        exif = image.getexif()
        exif[274] = 6
        stream = BytesIO()
        image.save(stream, "JPEG", exif=exif)
        with self.post(stream.getvalue(), 480) as response:
            result = json.load(response)
        self.assertEqual(
            (result["width"], result["height"], result["detections"]), (240, 480, [])
        )

    def test_bad_inputs_return_json_and_server_recovers(self):
        for payload, size, headers, status in [
            (b"bad", 1280, {}, 400),
            (b"bad", 32, {}, 400),
            (b"bad", 480, {"Origin": "https://other.invalid"}, 403),
        ]:
            with self.subTest(status=status):
                with self.assertRaises(HTTPError) as caught:
                    self.post(payload, size, **headers)
                self.assertEqual(caught.exception.code, status)
                self.assertTrue(json.load(caught.exception)["error"])
        with urlopen(self.url + "/samples/board.jpg") as response:
            self.assertEqual(response.headers.get_content_type(), "image/jpeg")
            with self.post(response.read()) as tested:
                labels = {o["label"] for o in json.load(tested)["detections"]}
        self.assertEqual(labels, {"green_circle", "red_triangle", "blue_square"})

    def test_webp_and_bounded_upload(self):
        from unittest.mock import patch

        stream = BytesIO()
        Image.new("RGB", (30, 20), "white").save(stream, "WEBP")
        with self.post(stream.getvalue()) as response:
            self.assertEqual(json.load(response)["detections"], [])
        for limit, value in [("MAX_BYTES", 20), ("MAX_PIXELS", 400)]:
            with self.subTest(limit=limit), patch.object(upload_web, limit, value):
                with self.assertRaises(HTTPError) as caught:
                    self.post(stream.getvalue())
                self.assertEqual(caught.exception.code, 413)

    def test_orientation_and_alpha_compositing_work_on_reduced_raster(self):
        from unittest.mock import patch

        stream = BytesIO()
        Image.new("RGBA", (1600, 1000), (10, 10, 220, 0)).save(stream, "PNG")
        transpose = upload_web.ImageOps.exif_transpose

        def check_size(image, **kwargs):
            self.assertLessEqual(max(image.size), 480)
            return transpose(image, **kwargs)

        with patch.object(
            upload_web.ImageOps, "exif_transpose", side_effect=check_size
        ):
            result = upload_web.analyze(stream.getvalue(), 480)
        self.assertEqual(result["detections"], [])

    def test_tunnel_can_forward_a_different_local_browser_port(self):
        stream = BytesIO()
        Image.new("RGB", (10, 10), "white").save(stream, "PNG")
        with self.post(
            stream.getvalue(), Host="localhost:56789", Origin="http://localhost:56789"
        ) as response:
            self.assertEqual(json.load(response)["width"], 10)
        with self.assertRaises(HTTPError) as denied:
            self.post(
                stream.getvalue(),
                Host="foreign.invalid:56789",
                Origin="http://foreign.invalid:56789",
            )
        self.assertEqual(denied.exception.code, 403)

    def test_resized_png_color_key_cannot_bleed_into_preview(self):
        import base64

        image = Image.new("RGB", (1200, 1200), "white")
        ImageDraw.Draw(image).ellipse((150, 150, 900, 900), fill=(0, 140, 0))
        stream = BytesIO()
        image.save(stream, "PNG", transparency=(0, 140, 0))
        result = upload_web.analyze(stream.getvalue(), 480)
        preview = base64.b64decode(result["preview"].split(",", 1)[1])
        with Image.open(BytesIO(preview)) as recovered:
            self.assertEqual(recovered.getextrema(), ((255, 255),) * 3)
