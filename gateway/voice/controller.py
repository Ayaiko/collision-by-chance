"""Turn a Thai intent into a camera-guided trip in the local rover simulator."""

import argparse
import json
import subprocess
import sys
import time
import wave
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from speech import command_supported, source, transcribe, utterance
from vision import red_bottles

# 105 px focal length times 0.40 m nominal bottle height at the camera reference.
TARGET_HEIGHT_PX = 63
TICK_S = 0.040


class Simulator:
    def __init__(self, port):
        self.origin = f"http://127.0.0.1:{port}"

    def fetch(self, endpoint, data=None):
        request = Request(self.origin + endpoint)
        if data is not None:
            request.data = json.dumps(data).encode()
            request.add_header("Content-Type", "application/json")
        with urlopen(request, timeout=0.16) as response:
            return response.read()

    def control(self, action, **parameters):
        return json.loads(self.fetch("/api/control", dict(action=action, **parameters)))

    def state(self):
        return json.loads(self.fetch("/api/state"))


def travel(sim, speech_end):
    lease = None
    sequence = 0
    first_motion_at = None
    first_target_at = None
    arrived_height = None
    outcome = "timeout"
    deadline = time.monotonic() + 12
    try:
        while time.monotonic() < deadline:
            tick = time.monotonic()
            targets = red_bottles(sim.fetch("/api/camera.ppm"))
            if len(targets) != 1:
                outcome = "target_missing" if not targets else "target_ambiguous"
                break
            target = targets[0]
            if first_target_at is None:
                first_target_at = time.monotonic()
            error = target.horizontal_offset
            if abs(error) <= 0.075 and target.height_px >= TARGET_HEIGHT_PX:
                arrived_height, outcome = target.height_px, "arrived"
                break
            if lease is None:
                lease = sim.control("arm", mode="MANUAL")["lease"]
            direction = ("right" if error > 0 else "left") if abs(error) > 0.075 else "forward"
            sequence += 1
            sim.control("pulse", lease=lease, seq=sequence, direction=direction)
            if first_motion_at is None:
                first_motion_at = sim.state()["first_motion_at"]
            time.sleep(max(0, tick + TICK_S - time.monotonic()))
    except HTTPError as error:
        outcome = json.loads(error.read()).get("error", "sim_rejected")
    finally:
        if lease is not None:
            try:
                sim.control("release", lease=lease)
            except HTTPError as error:
                if error.code != 409:
                    raise
    state = sim.state()
    if lease is not None and first_motion_at is None:
        first_motion_at = state["first_motion_at"]
    return {
        "outcome": outcome,
        "speech_end_to_first_target_s": first_target_at - speech_end if first_target_at is not None else None,
        "speech_end_to_motion_s": first_motion_at - speech_end if first_motion_at is not None else None,
        "speech_end_to_stop_s": time.monotonic() - speech_end,
        "target_height_px_at_stop": arrived_height,
        "collisions": state["collisions"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--wav", type=Path)
    selection.add_argument("--mic", action="store_true")
    parser.add_argument("--device", default="default", help="ALSA capture device for --mic")
    parser.add_argument("--whisper", default="whisper-cli")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--rms", type=float, default=380)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    try:
        if args.mic:
            print("พร้อมฟัง", file=sys.stderr, flush=True)
        with source(args.wav, args.device) as blocks:
            samples, speech_end = utterance(blocks, args.rms)
        captured_at = time.monotonic()
        words = transcribe(samples, args.whisper, args.model, args.threads)
        recognized_at = time.monotonic()
        report = {
            "transcript": words,
            "input": "microphone" if args.mic else "replayed_wav",
            "speech_end_to_audio_ready_s": captured_at - speech_end,
            "asr_s": recognized_at - captured_at,
        }
        if not command_supported(words):
            report.update(outcome="unsupported_command", speech_end_to_motion_s=None)
        else:
            report.update(travel(Simulator(args.port), speech_end))
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["outcome"] == "arrived" else 2
    except (OSError, ValueError, RuntimeError, URLError, TimeoutError, wave.Error, subprocess.TimeoutExpired) as error:
        print(f"voice: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
