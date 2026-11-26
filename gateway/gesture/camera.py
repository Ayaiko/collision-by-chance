"""Read a camera and classify hands with MediaPipe on the same machine."""

import argparse
import time
from pathlib import Path

import cv2
import mediapipe as mp

from controller import GestureController, SimCommands


class Detector:
    def __init__(self, model):
        vision = mp.tasks.vision
        self.recognizer = vision.GestureRecognizer.create_from_options(
            vision.GestureRecognizerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=2,
            )
        )
        self.timestamp = -1

    def detect(self, bgr, captured_at):
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        self.timestamp = max(self.timestamp + 1, int(captured_at * 1000))
        result = self.recognizer.recognize_for_video(image, self.timestamp)
        return [(group[0].category_name, group[0].score) if group else ("None", 0)
                for group in result.gestures]

    def close(self):
        self.recognizer.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--camera", type=int, default=0, help="OpenCV camera index, e.g. /dev/video0")
    parser.add_argument("--port", type=int, default=8765, help="local simulator port")
    args = parser.parse_args()
    if not args.model.is_file():
        parser.error("gesture model file does not exist")
    capture = cv2.VideoCapture(args.camera)
    if not capture.isOpened():
        capture.release()
        parser.exit(1, f"Camera {args.camera} did not open. Check connection and video permissions.\n")
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    controller = GestureController(SimCommands(args.port))
    detector = None
    try:
        detector = Detector(args.model)
        last = None
        while True:
            captured_at = time.monotonic()
            ok, frame = capture.read()
            if not ok:
                controller.stop()
                parser.exit(1, "Camera stopped delivering frames.\n")
            detections = detector.detect(frame, captured_at)
            status = controller.update(detections, captured_at)
            if status != last:
                print(status, flush=True)
                last = status
    except KeyboardInterrupt:
        pass
    finally:
        controller.stop()
        capture.release()
        if detector is not None:
            detector.close()


if __name__ == "__main__":
    main()
