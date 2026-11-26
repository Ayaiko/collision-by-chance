#!/usr/bin/env python3
"""Record a Raspberry Pi front-camera clip for offline wall detection."""

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def positive_int(text):
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return value


def capture_command(args, path):
    if args.camera == "csi":
        return [
            "rpicam-vid", "--nopreview", "--timeout", str(args.seconds * 1000),
            "--width", str(args.width), "--height", str(args.height),
            "--framerate", str(args.fps), "--codec", "libav", "--libav-format", "mp4",
            "--bitrate", "5000000", "--output", str(path),
        ]
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin", "-n",
        "-f", "v4l2", "-framerate", str(args.fps), "-video_size", f"{args.width}x{args.height}",
    ]
    if args.mjpeg:
        command.extend(["-input_format", "mjpeg"])
    return command + [
        "-i", args.device, "-t", str(args.seconds), "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-fps_mode", "passthrough", "-movflags", "+faststart", str(path),
    ]


def video_info(path):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate,nb_frames:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(probe.stdout)
    if not data.get("streams") or float(data.get("format", {}).get("duration", 0)) <= 0:
        raise ValueError("camera did not produce a playable clip")
    return data["streams"][0], float(data["format"]["duration"])


def record(args, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"{output} already exists")
    with tempfile.TemporaryDirectory(prefix=".record-wall-", dir=output.parent) as folder:
        staged = Path(folder) / "capture.mp4"
        print(f"Recording for {args.seconds} seconds → {output}", flush=True)
        subprocess.run(capture_command(args, staged), check=True)
        stream, duration = video_info(staged)
        os.link(staged, output)  # Publish only a readable clip and preserve any existing file.
    print(f"Saved {output.resolve()}")
    print(f"{stream['width']}×{stream['height']} • avg fps {stream['avg_frame_rate']} • "
          f"{duration:.2f} s • {stream.get('nb_frames', '?')} frames")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", choices=("usb", "csi"), default="usb")
    parser.add_argument("--device", default="/dev/video0", help="V4L2 device for a USB camera")
    parser.add_argument("--mjpeg", action="store_true", help="Request MJPEG from a USB camera")
    parser.add_argument("--seconds", type=positive_int, default=20)
    parser.add_argument("--width", type=positive_int, default=640)
    parser.add_argument("--height", type=positive_int, default=480)
    parser.add_argument("--fps", type=positive_int, default=30)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.mjpeg and args.camera != "usb":
        parser.error("--mjpeg applies to USB cameras")
    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    output = args.out or Path.home() / "recordings" / f"wall-{timestamp}.mp4"
    if output.suffix.lower() != ".mp4":
        parser.error("--out must end in .mp4")
    if args.width % 2 or args.height % 2:
        parser.error("choose even values for --width and --height")
    for dependency in ("rpicam-vid" if args.camera == "csi" else "ffmpeg", "ffprobe"):
        if shutil.which(dependency) is None:
            parser.exit(1, f"Missing {dependency}. Install ffmpeg and, for CSI, rpicam-apps.\n")
    try:
        record(args, output)
    except KeyboardInterrupt:
        parser.exit(130, "Recording canceled.\n")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Recording failed: {error}\n")


if __name__ == "__main__":
    main()
