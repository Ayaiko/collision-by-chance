"""Map detected gestures to the simulator's existing Manual lease."""

import json
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

MOVEMENT = {"Pointing_Up": "forward"}
STOP_GESTURE = "Open_Palm"
CONFIDENCE = 0.65
CONFIRM_FRAMES = 3
PULSE_INTERVAL = 0.09
MAX_FRAME_AGE = 0.20


def choose_action(detections):
    labels = [label for label, score in detections if score >= CONFIDENCE]
    if STOP_GESTURE in labels:
        return "stop"
    return MOVEMENT.get(labels[0]) if len(detections) == 1 and labels else None


class SimCommands:
    def __init__(self, port):
        self.url = f"http://127.0.0.1:{port}/api/control"

    def __call__(self, action, **parameters):
        request = Request(
            self.url, json.dumps(dict(action=action, **parameters)).encode(),
            {"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=0.15) as response:
            return json.load(response)


class GestureController:
    def __init__(self, command, clock=time.monotonic):
        self.command, self.clock = command, clock
        self.lease = None
        self.blocked = False
        self.candidate = None
        self.count = 0
        self.seq = 0
        self.pulsed_at = float("-inf")

    def stop(self):
        was_active = self.lease is not None
        self.lease, self.candidate, self.count = None, None, 0
        if was_active:
            try:
                self.command("stop")
            except (URLError, TimeoutError):
                # The simulator watchdog expires the lease if HTTP is unavailable.
                return "watchdog"
            return "stop"
        return "idle"

    def update(self, detections, captured_at):
        now = self.clock()
        action = choose_action(detections) if 0 <= now - captured_at <= MAX_FRAME_AGE else None
        if action is None or action == "stop":
            self.blocked = False
            return self.stop()
        if self.blocked:
            return "waiting_for_release"
        if self.candidate == action:
            self.count += 1
        else:
            self.candidate, self.count = action, 1
        if self.count < CONFIRM_FRAMES:
            return "confirming"
        if now - self.pulsed_at < PULSE_INTERVAL:
            return action
        try:
            if self.lease is None:
                self.lease = self.command("arm", mode="MANUAL")["lease"]
                self.seq = 0
            if self.clock() - captured_at > MAX_FRAME_AGE:
                return self.stop()
            self.seq += 1
            self.command("pulse", lease=self.lease, seq=self.seq, direction=action)
            self.pulsed_at = self.clock()
            return action
        except (URLError, TimeoutError):
            self.lease = None
            self.blocked = True
            return "waiting_for_release"
