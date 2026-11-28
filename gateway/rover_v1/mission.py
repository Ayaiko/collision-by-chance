"""Mission manager (IF-13), forward-only navigator (IF-12), a 1-D simulated
corridor for scenario tests, and the single command owner that turns mission
intents into v1 serial commands through the bridge.

Navigation and AI never produce PWM: they emit MotionIntent only. The ESP32
remains the final safety authority. The navigator is the first bench policy
(forward or stop); turning/scanning stays disabled until physical clearance
and turn tests exist.
"""
import itertools
from dataclasses import dataclass

from .interfaces import Detection, Motion, MissionUpdate, MotionIntent, Observation, Sample
from .serial_bridge import BridgeError

TARGETS = ("green_circle", "red_triangle", "blue_square")
ACTIVE = ("EXPLORE", "VERIFY")
STOP_INTENT = MotionIntent("STOP", 0, "hold")


class MissionError(RuntimeError):
    pass


class ForwardNavigator:
    """Bench policy: drive forward only while the path is verifiably clear."""

    def __init__(self, clear_mm=350, speed_pct=20):
        self.clear_mm, self.speed_pct = clear_mm, speed_pct

    def decide(self, observation):
        d, o = observation.distance, observation.obstacle
        if d.valid and o.valid and d.value > self.clear_mm and not o.value:
            return MotionIntent("FORWARD", self.speed_pct, "path_clear")
        return MotionIntent("STOP", 0, "no_clear_path")


class MissionController:
    def __init__(self, navigator, clock_ms, *, confirm_frames=3, confirm_window_ms=1000,
                 min_confidence=0.7, search_timeout_ms=120000):
        self.navigator, self.clock_ms = navigator, clock_ms
        self.confirm_frames, self.confirm_window_ms = confirm_frames, confirm_window_ms
        self.min_confidence, self.search_timeout_ms = min_confidence, search_timeout_ms
        self.reset()

    # ----------------------------------------------------------- operator API
    def reset(self):
        self.state, self.reason, self.target = "IDLE", "reset", None
        self.started_ms = self.verify_started_ms = None
        self.confirmations = {}  # frame_id -> Pi receipt time

    def select(self, target):
        if target not in TARGETS:
            raise MissionError("unknown_target")
        if self.state not in ("IDLE", "READY"):
            raise MissionError(f"cannot_select_in_{self.state}")
        self.target, self.state, self.reason = target, "READY", "target_selected"

    def start(self):
        if self.state != "READY" or self.target is None:
            raise MissionError(f"cannot_start_in_{self.state}")
        self.state, self.reason = "EXPLORE", "started"
        self.started_ms = self.clock_ms()
        self.confirmations.clear()

    def stop(self):
        self.state, self.reason = "STOPPED", "operator_stop"

    # ------------------------------------------------------------------ step
    def _update(self, state, reason, intent=STOP_INTENT):
        self.state, self.reason = state, reason
        return MissionUpdate(state=state, intent=intent, reason=reason)

    def step(self, observation, detections, camera_health="ok"):
        if self.state not in ACTIVE:
            return MissionUpdate(self.state, STOP_INTENT, self.reason)
        now = self.clock_ms()
        if camera_health != "ok":
            return self._update("FAULT", f"camera_{camera_health}")
        if not (observation.distance.valid and observation.obstacle.valid
                and observation.motion.valid):
            return self._update("FAULT", "sensor_invalid")
        if now - self.started_ms >= self.search_timeout_ms:
            return self._update("BLOCKED", "search_exhausted")

        for d in detections:
            if d.valid and d.label == self.target and d.confidence >= self.min_confidence:
                self.confirmations.setdefault(d.frame_id, now)
        self.confirmations = {f: t for f, t in self.confirmations.items()
                              if now - t < self.confirm_window_ms}

        if self.state == "VERIFY":
            if len(self.confirmations) >= self.confirm_frames:
                return self._update("FOUND", "target_confirmed")
            if now - self.verify_started_ms < self.confirm_window_ms:
                return self._update("VERIFY", "verifying")
            self.confirmations.clear()
            intent = self.navigator.decide(observation)
            if intent.action == "STOP":
                return self._update("BLOCKED", intent.reason)
            return self._update("EXPLORE", "not_confirmed", intent)

        if self.confirmations:  # EXPLORE: stop before verifying a candidate
            self.verify_started_ms = now
            return self._update("VERIFY", "candidate")
        intent = self.navigator.decide(observation)
        if intent.action == "STOP":
            return self._update("BLOCKED", intent.reason)
        return self._update("EXPLORE", "exploring", intent)


# --------------------------------------------------------------- simulation
@dataclass(frozen=True)
class Sign:
    position_mm: int
    label: str


class CorridorScene:
    """Straight corridor ending in a wall; signs on the side walls. SIMULATED."""
    simulated = True
    LEVEL = Motion((0.0, 0.0, 9.81), (0.0, 0.0, 0.0), 0.0, 0.0)

    def __init__(self, wall_mm, signs, view_mm=500, mm_per_step=40, obstacle_mm=100,
                 confidence=0.9):
        self.wall_mm, self.signs, self.view_mm = wall_mm, list(signs), view_mm
        self.mm_per_step, self.obstacle_mm, self.confidence = mm_per_step, obstacle_mm, confidence
        self.position_mm, self.collisions = 0, 0
        self._frames = itertools.count(1)

    def observation(self, now_ms):
        distance = max(0, min(4000, self.wall_mm - self.position_mm))
        return Observation(Sample(distance, True, now_ms), Sample(self.LEVEL, True, now_ms),
                           Sample(1500, True, now_ms), Sample(distance < self.obstacle_mm, True, now_ms))

    def detections(self, now_ms):
        frame_id = next(self._frames)
        return tuple(Detection(frame_id=frame_id, label=s.label, confidence=self.confidence,
                               bbox_xyxy=(0, 0, 32, 32), inference_ms=0.0, valid=True)
                     for s in self.signs if 0 < s.position_mm - self.position_mm <= self.view_mm)

    def apply(self, intent):
        if intent.action == "FORWARD":
            self.position_mm += self.mm_per_step
            if self.position_mm >= self.wall_mm:
                self.collisions += 1
                self.position_mm = self.wall_mm


# ------------------------------------------------------------ command owner
class CommandOwner:
    """The only producer of motion commands. Forward-only bench policy.

    FORWARD: arm a fresh session if needed (bound to the newest telemetry seq),
    wait for the node's accepted status, then send one drive per call with an
    increasing seq and TTL ≤ 300 ms. STOP: send one stop and forget the session.
    Bridge refusals are returned, never retried or queued.
    """
    TTL_MS = 300

    def __init__(self, bridge, session_prefix="s"):
        self.bridge, self.prefix = bridge, session_prefix
        self._sessions = itertools.count(1)
        self._stops = itertools.count(1)
        self.session_id, self.seq, self._stopped = None, 0, False

    def apply(self, action, speed_pct):
        if action == "STOP":
            return self._stop()
        if action != "FORWARD":
            raise MissionError("movement_not_permitted")
        b = self.bridge
        if not b.connected or b.latest_telemetry is None:
            return "no_link"
        observed = b.latest_telemetry["seq"]
        try:
            if b.session_armed and b.session_id == self.session_id:
                self.seq += 1
                b.send(dict(v=1, type="drive", boot_id=b.boot_id, session_id=self.session_id,
                            command_id=f"{self.session_id}-{self.seq}", seq=self.seq,
                            observed_seq=observed, action="FORWARD", speed_pct=speed_pct,
                            ttl_ms=self.TTL_MS))
                return "drive_sent"
            if b.pending_arm:
                return "awaiting_arm_ack"
            self.session_id, self.seq = f"{self.prefix}{next(self._sessions)}", 1
            b.send(dict(v=1, type="arm", boot_id=b.boot_id, session_id=self.session_id,
                        command_id=f"{self.session_id}-arm", seq=1, observed_seq=observed))
            self._stopped = False
            return "arm_sent"
        except BridgeError as exc:
            return str(exc)

    def _stop(self):
        if self._stopped and not self.bridge.session_armed:
            return "already_stopped"
        self.bridge.send(dict(v=1, type="stop", command_id=f"{self.prefix}stop{next(self._stops)}"))
        self._stopped, self.session_id = True, None
        return "stop_sent"
