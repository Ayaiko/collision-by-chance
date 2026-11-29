"""Raspberry Pi CSI frame source for the loopback vision preview."""

from time import monotonic_ns

from .interfaces import Frame


class PicameraSource:
    simulated = False

    def __init__(self):
        from picamera2 import Picamera2

        camera_index = next(
            (
                index
                for index, info in enumerate(Picamera2.global_camera_info())
                if "usb" not in info["Id"].lower()
            ),
            None,
        )
        if camera_index is None:
            raise RuntimeError("No CSI camera detected")
        camera = Picamera2(camera_index)
        try:
            # Picamera2 calls the packed [R,G,B] byte order BGR888.
            config = camera.create_video_configuration(
                main={"size": (960, 540), "format": "BGR888"},
                controls={"FrameRate": 15},
                queue=False,
            )
            camera.configure(config)
            camera.start()
        except (RuntimeError, OSError, ValueError):
            camera.close()
            raise
        self.camera = camera
        self.frame_id = 0

    def capture(self):
        rgb = self.camera.capture_array("main", wait=2.0)
        captured_ms = monotonic_ns() // 1_000_000
        height, width, channels = rgb.shape
        if channels != 3 or rgb.dtype.name != "uint8":
            raise ValueError("CSI frame is not packed RGB888")
        self.frame_id += 1
        return Frame(self.frame_id, captured_ms, width, height, rgb.tobytes())

    def close(self):
        self.camera.close()
