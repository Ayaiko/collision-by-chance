"""Local read-only trace of ESP32 sensors and optional CSI navigation decisions."""

from contextlib import ExitStack
from dataclasses import asdict, replace
import json
import sys
import time

from .interfaces import MissionUpdate, Sample
from .navigation import NavConfig, ReactiveNavigationMission, STOP
from .pi_adapters import CameraMonitor
from .serial_bridge import BridgeError, PySerialTransport, SerialBridge, discover_port
from .service import observation_from


class LiveNavigationObserver:
    def __init__(self, transport, *, clock_ms, target=None, camera=None, detector=None):
        for name, source in (("transport", transport), ("camera", camera), ("detector", detector)):
            if getattr(source, "simulated", False):
                raise ValueError(f"simulated_{name}")
        if target is not None and (camera is None or detector is None):
            raise ValueError("navigation observation needs a camera and detector")
        self.clock_ms = clock_ms
        self.bridge = SerialBridge(transport, clock_ms)
        self.config = NavConfig()
        self.camera, self.detector = camera, detector
        self.monitor = CameraMonitor(self.config.frame_max_age_ms, clock_ms)
        self.mission = None
        if target is not None:
            self.mission = ReactiveNavigationMission(clock_ms, self.config, live=True)
            self.mission.select(target)
        self.fault = None
        self.last_poll_ms = clock_ms()
        self.telemetry_poll_gap_ms = 0
        self.telemetry_trusted = False

    def _camera_reading(self):
        if self.camera is None:
            return None, ()
        frame, detections = None, ()
        try:
            frame = self.camera.capture()
        except (OSError, RuntimeError, ValueError):
            self.monitor.failed("camera_error")
        else:
            if frame.captured_ms > self.clock_ms():
                self.monitor.failed("future_frame")
            elif self.monitor.accept(frame):
                try:
                    detections = tuple(self.detector(frame))
                except Exception:  # Driver/model failure is distinct from a frame with no detections.
                    self.monitor.failed("vision_error")
        return frame, detections

    def step(self):
        poll_ms = self.clock_ms()
        gap_ms = poll_ms - self.last_poll_ms
        self.last_poll_ms = poll_ms
        bridge = self.bridge
        previous_telemetry = bridge.latest_telemetry
        node_frames, errors = [], []
        for event in bridge.poll():
            if event[0] == "reboot":
                self.fault = self.fault or "node_reboot"
            elif event[0] == "error":
                errors.append(event[1])
            elif event[0] == "frame":
                payload = event[1]
                if payload.get("simulated", False):
                    self.fault = self.fault or "simulated_telemetry"
                    continue
                if payload.get("motor_enabled", False):
                    self.fault = self.fault or "node_reports_motion_enabled"
                node_frames.append(payload)

        telemetry = bridge.latest_telemetry
        if telemetry is not previous_telemetry or errors:
            self.telemetry_trusted = telemetry is not None and not errors
        if telemetry is not previous_telemetry:
            self.telemetry_poll_gap_ms = gap_ms
        if gap_ms > self.config.max_observation_age_ms and telemetry is not None:
            # Buffered frames have no OS arrival timestamp after a long polling gap.
            if self.mission is not None:
                self.fault = self.fault or "serial_poll_gap"
        frame, detections = (None, ()) if self.fault else self._camera_reading()
        now = self.clock_ms()
        age_ms = None if bridge.latest_received_ms is None else now - bridge.latest_received_ms
        # A frame could have been buffered for the whole interval before its poll.
        age_bound_ms = None if age_ms is None else age_ms + self.telemetry_poll_gap_ms
        fresh = (
            not self.fault and self.telemetry_trusted and bridge.connected
            and not telemetry["simulated"] and age_bound_ms is not None
            and 0 <= age_bound_ms <= self.config.max_observation_age_ms
        )
        observation = observation_from(telemetry, fresh, now)
        stale = []
        if fresh:
            for name, sample in telemetry["samples"].items():
                node_age_ms = telemetry["uptime_ms"] - sample["sample_ms"]
                if sample["valid"] and node_age_ms + age_bound_ms > self.config.max_observation_age_ms:
                    stale.append(name)
            if stale:
                observation = replace(observation, **{
                    name: Sample(None, False, telemetry["samples"][name]["sample_ms"], "sample_stale")
                    for name in stale
                })
            distance = observation.distance
            if distance.valid and distance.value > self.config.sensor_max_mm:
                observation = replace(
                    observation, distance=Sample(None, False, distance.sampled_ms, "out_of_range"),
                )

        camera_health = self.monitor.health() if self.camera is not None else None
        decision = self._decide(observation, detections, fresh, camera_health)
        return {
            "type": "observation",
            "pi_ms": now,
            "serial": {"connected": bridge.connected, "fresh": fresh, "age_ms": age_ms,
                       "poll_ms": poll_ms, "gap_ms": gap_ms, "age_bound_ms": age_bound_ms,
                       "telemetry_received_ms": bridge.latest_received_ms,
                       "frames": node_frames, "errors": errors, "stale_samples": stale},
            "camera": None if self.camera is None else {
                "health": camera_health,
                "frame_id": frame.frame_id if frame is not None else None,
                "captured_ms": frame.captured_ms if frame is not None else None,
                "detections": [asdict(item) for item in detections],
            },
            "fault": self.fault,
            "decision": asdict(decision) if decision is not None else None,
        }

    def _decide(self, observation, detections, fresh, camera_health):
        if self.mission is None:
            return None
        if self.fault:
            return MissionUpdate("FAULT", STOP, self.fault)
        if self.mission.state == "IDLE":
            if not fresh or camera_health != "ok":
                return MissionUpdate("IDLE", STOP, "waiting_for_live_inputs")
            self.mission.start()
        latest = self.monitor.last
        return self.mission.step(
            observation, detections, camera_health,
            frame_ms=latest.captured_ms if latest is not None else None,
        )


def run_observation(*, serial_port, target, seconds, period_ms):
    """Open the physical inputs, stream a JSONL report and close all devices."""
    try:
        with ExitStack() as stack:
            port = serial_port or discover_port()
            camera = detector = None
            if target is not None:
                import cv2
                import numpy as np

                from .live_camera import PicameraSource
                from .vision import OpenCvSymbolDetector

                cv2.setNumThreads(2)
                cv2.ocl.setUseOpenCL(False)
                camera = PicameraSource()
                stack.callback(camera.close)
                detector = OpenCvSymbolDetector(cv2, np)
            transport = PySerialTransport(port, read_only=True)
            stack.callback(transport.close)
            return _observe(transport, target, camera, detector, seconds, period_ms)
    except (BridgeError, ImportError, OSError, RuntimeError, ValueError) as exc:
        print(f"Observation failed: {exc}", file=sys.stderr)
        return 1


def _observe(transport, target, camera, detector, seconds, period_ms):
    def clock_ms():
        return time.monotonic_ns() // 1_000_000

    observer = LiveNavigationObserver(
        transport, clock_ms=clock_ms, target=target, camera=camera, detector=detector,
    )
    deadline = clock_ms() + max(1, int(seconds * 1000))
    telemetry_count = 0
    camera_ready = serial_fresh = False
    decision = fault = None
    print(json.dumps({"type": "start", "format": 1, "target": target, "motion_allowed": False,
                      "pi_ms": clock_ms(), "utc_ms": time.time_ns() // 1_000_000}), flush=True)
    try:
        while True:
            start = clock_ms()
            record = observer.step()
            telemetry_count += sum(frame["type"] == "telemetry" for frame in record["serial"]["frames"])
            print(json.dumps(record), flush=True)
            fault, decision = record["fault"], record["decision"]
            serial_fresh = record["serial"]["fresh"]
            if record["camera"] is not None and record["camera"]["health"] == "ok":
                camera_ready = True
            remaining_ms = deadline - clock_ms()
            if fault or remaining_ms <= 0:
                break
            time.sleep(max(0, min(period_ms - (clock_ms() - start), remaining_ms)) / 1000)
    except KeyboardInterrupt:
        pass
    if fault is None:
        if not telemetry_count:
            fault = "no_live_telemetry"
        elif decision is not None and decision["state"] == "FAULT":
            fault = decision["reason"]
        elif not serial_fresh:
            fault = "live_telemetry_not_fresh"
        elif target is not None and not camera_ready:
            fault = "no_usable_csi_frame"
        elif decision is not None and decision["state"] == "IDLE":
            fault = "live_inputs_not_ready"
    print(json.dumps({"type": "summary", "real_telemetry_frames": telemetry_count,
                      "decision": decision, "fault": fault, "motion_allowed": False}), flush=True)
    return int(fault is not None)
