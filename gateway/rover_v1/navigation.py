"""Reactive navigation for searching an unknown, unstructured indoor area (IF-12/IF-13 v1b).

Not a maze solver: no corridors, junctions, grid, map, markers or absolute pose.
Behaviour-based loop: validate freshness -> local safety -> vision -> stop and
verify a candidate -> otherwise move forward slowly while clear, stop before an
obstacle, scan alternative headings with gyro-measured in-place rotation (only
when turning is commissioned), pick an admissible heading by weighted score,
execute one bounded command, repeat until success, timeout or fault.

Inputs are only what the physical interfaces provide (Observation, Detection,
camera health, Pi monotonic times). Outputs are MotionIntent (no PWM) and
NavigationDecision records. Safety checks run before scoring on every tick and
no weight can override them. Physical turning stays disabled unless a
commissioning record exists: the forward VL53L0X cannot see side/rear clearance.
No reversing. Never reports NOT_FOUND: exhaustion is SEARCH_TIMEOUT/INCOMPLETE.
"""
import json
import math
import random
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from .interfaces import MissionUpdate, MotionIntent
from .mission import MissionError

_TARGETS_FILE = Path(__file__).resolve().parents[2] / "shared" / "rover_v1" / "targets.json"
TARGETS = tuple(json.loads(_TARGETS_FILE.read_text(encoding="utf-8"))["targets"])

NAV_STATES = ("IDLE", "ARMING", "EXPLORING", "SCANNING", "SELECTING_DIRECTION", "TURNING",
              "MOVING", "OBSTACLE_STOP", "RECOVERY", "TARGET_VERIFY", "MISSION_COMPLETE",
              "SEARCH_TIMEOUT", "INCOMPLETE", "FAULT", "EMERGENCY_STOP")
TERMINAL = ("MISSION_COMPLETE", "SEARCH_TIMEOUT", "INCOMPLETE", "FAULT", "EMERGENCY_STOP")
ACTIVE_STATES = tuple(s for s in NAV_STATES if s not in TERMINAL and s != "IDLE")
COMM_REASONS = ("stale", "no_telemetry")  # produced by observation_from on link loss
STOP = MotionIntent("STOP", 0, "hold")


class NavigationError(MissionError):
    """Operator/configuration errors; a MissionError so GatewayService handles it identically."""


def wrap_deg(a):
    return (a + 180.0) % 360.0 - 180.0


@dataclass(frozen=True)
class NavConfig:
    """All distances/speeds are uncalibrated bench examples (see wiki/open-questions)."""
    clear_mm: int = 450            # MOVING stops at or below this forward range
    stop_mm: int = 350             # node gate threshold; reaching it counts as a safety intervention
    admit_margin_mm: int = 150     # a heading is admissible at >= clear_mm + margin
    slow_mm: int = 800
    speed_pct: int = 20
    slow_speed_pct: int = 12
    sensor_max_mm: int = 2000      # VL53L0X: beyond this the node reports out_of_range (invalid)
    segment_ms: int = 4000         # bounded forward segment, then stop-and-scan
    settle_ms: int = 200
    scan_headings_deg: tuple = (0, 25, 50, 75, -25, -50, -75)  # 25 deg = contiguous ToF cones
    recovery_headings_deg: tuple = (0, 30, 60, 90, 120, 150, 180)  # one side, away from the blockage
    tof_half_fov_deg: float = 12.5  # VL53L0X cone
    corridor_half_width_mm: int = 170  # half chassis width + margin (pending chassis measurement)
    corridor_horizon_mm: int = 550     # forward distance a segment may cover before re-checking
    bump_accel_ms2: float = 4.0        # horizontal accel magnitude treated as contact (uncalibrated)
    cone_exit_mm: int = 200        # forward range jumping up while driving = obstacle left the cone
    clearance_cap_mm: int = 1500
    clearance_weight: float = 1.0
    turn_weight: float = 0.35
    repetition_weight: float = 0.6
    uncertainty_weight: float = 0.4
    random_weight: float = 0.15
    max_random_weight: float = 0.45
    history_len: int = 12
    max_recoveries: int = 3
    stuck_window_ms: int = 1500
    stuck_min_progress_mm: int = 40
    search_timeout_ms: int = 300000
    sensor_grace_ms: int = 500
    max_observation_age_ms: int = 300
    frame_max_age_ms: int = 500
    candidate_confidence: float = 0.5
    confirm_confidence: float = 0.7
    confirm_frames: int = 3
    confirm_window_ms: int = 1500
    verify_timeout_ms: int = 2500
    rejected_cooldown_ms: int = 6000
    arm_settle_ms: int = 300
    max_tilt_deg: float = 15.0
    dark_raw_threshold: int = 3000  # KY-018 raw ADC; polarity/threshold need calibration
    dark_when_above: bool = True
    low_light_hold_ms: int = 3000
    blocked_wait_ms: int = 5000     # hold (no motion) for a moving obstacle to clear before INCOMPLETE
    gyro_sign: int = 1              # +1: gyro z positive = counter-clockwise = LEFT (mounting pending)


@dataclass(frozen=True)
class TurnProfile:
    """In-place rotation permission. Default: not commissioned -> never turns.

    `commissioned=True` needs `record_id` naming a commissioning record that
    measured the swept envelope, pivot drift and stopping on the real chassis.
    `min_front_mm`: forward range that must be clear (or out_of_range with KY-032
    clear) before and during every rotation tick.
    """
    commissioned: bool = False
    record_id: str | None = None
    min_front_mm: int = 120
    speed_pct: int = 25
    slow_speed_pct: int = 10
    step_deg: float = 45.0
    step_timeout_ms: int = 2500
    tolerance_deg: float = 4.0
    simulated: bool = False

    def __post_init__(self):
        if self.commissioned and not self.record_id:
            raise ValueError("commissioned_turn_profile_requires_record_id")


@dataclass(frozen=True)
class HeadingReading:
    rel_deg: float                 # relative to the scan frame (gyro-integrated)
    distance_mm: int | None
    valid: bool
    reason: str | None = None
    blocked: bool = False          # KY-032 reported an obstacle at this heading
    dark: bool = False


@dataclass(frozen=True)
class NavigationDecision:
    t_ms: int
    state: str
    reason: str
    chosen_rel_deg: float | None = None
    scores: tuple = ()


class ActionHistory:
    """Short-term record of chosen headings in the mission's gyro frame (drifts; short-term only)."""

    def __init__(self, maxlen=12, sigma_deg=35.0, decay=0.85):
        self.headings = deque(maxlen=maxlen)
        self.sigma, self.decay = sigma_deg, decay

    def record(self, heading_deg):
        self.headings.append(wrap_deg(heading_deg))

    def repetition(self, heading_deg):
        total = 0.0
        for age, h in enumerate(reversed(self.headings)):
            d = wrap_deg(heading_deg - h)
            total += self.decay ** age * math.exp(-(d / self.sigma) ** 2)
        return min(1.0, total / 2.0)

    def oscillating(self, window=6):
        if len(self.headings) < window:
            return False
        buckets = {round(wrap_deg(h) / 45.0) % 8 for h in list(self.headings)[-window:]}
        return len(buckets) <= 2


class DirectionScorer:
    def __init__(self, config, rng):
        self.c, self.rng = config, rng

    def admissible(self, r, readings=()):
        if not (r.valid and not r.blocked and r.distance_mm is not None
                and r.distance_mm >= self.c.clear_mm + self.c.admit_margin_mm):
            return False
        # The forward cone is ~25 degrees wide. A neighbouring reading whose nearest possible
        # return point lies inside the corridor the chassis will sweep vetoes this heading.
        c = self.c
        for n in readings:
            delta = abs(wrap_deg(n.rel_deg - r.rel_deg))
            if n is r or delta == 0 or delta > 90:
                continue
            if n.blocked and delta <= 60:
                return False
            if n.valid and n.distance_mm is not None:
                beta = math.radians(max(0.0, delta - c.tof_half_fov_deg))
                if (n.distance_mm * math.sin(beta) < c.corridor_half_width_mm
                        and n.distance_mm * math.cos(beta) < c.corridor_horizon_mm):
                    return False
        return True

    def score(self, r, current_rel_deg, history, yaw_offset_deg, random_weight=None, readings=()):
        if not self.admissible(r, readings):  # safety and evidence first; no weight can override
            return None
        c = self.c
        clearance = min(r.distance_mm, c.clearance_cap_mm) / c.clearance_cap_mm
        turn = abs(wrap_deg(r.rel_deg - current_rel_deg)) / 180.0
        repetition = history.repetition(yaw_offset_deg + r.rel_deg)
        uncertainty = (0.5 if r.distance_mm >= 0.95 * c.sensor_max_mm else 0.0) + (0.3 if r.dark else 0.0)
        w = c.random_weight if random_weight is None else random_weight
        noise = self.rng.uniform(-1.0, 1.0) * w if w > 0 else 0.0
        return (c.clearance_weight * clearance - c.turn_weight * turn
                - c.repetition_weight * repetition - c.uncertainty_weight * uncertainty + noise)

    def select(self, readings, history, yaw_offset_deg, current_rel_deg=0.0, random_weight=None):
        scores, best, best_score = {}, None, None
        for r in readings:
            s = self.score(r, current_rel_deg, history, yaw_offset_deg, random_weight, readings)
            scores[r.rel_deg] = s
            if s is not None and (best_score is None or s > best_score):
                best, best_score = r, s
        return best, scores


class YawTracker:
    """Relative yaw (degrees) from gyro z, integrated over node sample_ms deltas of one boot."""

    def __init__(self, gyro_sign=1, max_gap_ms=1000):
        self.sign, self.max_gap = gyro_sign, max_gap_ms
        self.yaw_deg, self.last_ms = 0.0, None
        self.time_reversed = False  # node clock went backwards (reboot): yaw is no longer trustworthy

    def update(self, sample):
        if not sample.valid or sample.value is None:
            return False
        t = sample.sampled_ms
        if self.last_ms is not None and t <= self.last_ms:
            if t < self.last_ms:
                self.time_reversed = True
            return False
        if self.last_ms is not None and t - self.last_ms <= self.max_gap:
            gz = sample.value.gyro_rad_s[2]
            self.yaw_deg += self.sign * math.degrees(gz) * (t - self.last_ms) / 1000.0
        self.last_ms = t
        return True


class ReactiveNavigationMission:
    """Explicit navigation state machine; drop-in for GatewayService (select/start/stop/reset/step)."""
    ACTIVE_STATES = ACTIVE_STATES

    def __init__(self, clock_ms, config=None, *, turn=None, rng=None, live=False):
        self.clock_ms, self.c = clock_ms, config or NavConfig()
        self.turn = turn or TurnProfile()
        if live and self.turn.simulated:
            raise NavigationError("live_mode_refuses_simulated_turn_profile")
        self.rng = rng or random.Random(0)
        self.scorer = DirectionScorer(self.c, self.rng)
        self.reset()

    # ---------------------------------------------------------- operator API
    def reset(self):
        self.state, self.reason, self.target = "IDLE", "reset", None
        self.started_ms = None
        self.yaw = YawTracker(self.c.gyro_sign)
        self.history = ActionHistory(self.c.history_len)
        self.decisions = deque(maxlen=500)
        self.confirmations, self.confirmed_frames = {}, ()
        self.recoveries = self.safety_interventions = self.rejected_candidates = self.scans = 0
        self._consecutive_recoveries = 0
        self._hold_since = self._low_light_since = self._arm_since = self._blocked_since = None
        self._cooldown_until = -1
        self._retreat_target = None
        self._last_arc_start = None    # start of the last rotation completed without contact
        self._recovery_dir = 1
        self._last_forward = None
        self._since = 0
        self._obs = None

    def select(self, target):
        if target not in TARGETS:
            raise NavigationError("unknown_target")
        if self.state != "IDLE":
            raise NavigationError(f"cannot_select_in_{self.state}")
        self.target, self.reason = target, "target_selected"

    def start(self):
        if self.state != "IDLE" or self.target is None:
            raise NavigationError(f"cannot_start_in_{self.state}")
        self.started_ms = self.clock_ms()
        self._set("ARMING", "started")

    def stop(self):
        self._set("EMERGENCY_STOP", "operator_stop")

    # -------------------------------------------------------------- helpers
    def _set(self, state, reason):
        if state != "RECOVERY":
            self._retreat_target = None  # a retreat target is only meaningful inside one RECOVERY
        self.state, self.reason = state, reason
        self._since = self.clock_ms()

    def _out(self, state, reason, intent=STOP):
        if (state, reason) != (self.state, self.reason):
            self._set(state, reason)
        return MissionUpdate(state=self.state, intent=intent, reason=self.reason)

    def _decide(self, reason, chosen=None, scores=()):
        self.decisions.append(NavigationDecision(self.clock_ms(), self.state, reason, chosen, scores))

    def _rel_yaw(self):
        return self.yaw.yaw_deg - self._frame_yaw

    def _dark(self, o):
        s = o.light
        if not s.valid or s.value is None:
            return True  # advisory sensor; unknown light is treated conservatively
        return s.value > self.c.dark_raw_threshold if self.c.dark_when_above else s.value < self.c.dark_raw_threshold

    def _turn_clear(self, o):
        if not self.turn.commissioned or not (o.obstacle.valid and o.motion.valid):
            return False
        if o.obstacle.value:
            return False
        d = o.distance
        return (d.valid and d.value is not None and d.value >= self.turn.min_front_mm) or (
            not d.valid and d.reason == "out_of_range")

    def _rotate(self, target_rel, now):
        """-> MotionIntent while rotating, None once within tolerance, 'stalled' on timeout."""
        err = wrap_deg(target_rel - self._rel_yaw())
        if not self.turn.commissioned or abs(err) <= self.turn.tolerance_deg:
            return None
        if now - self._turn_started > self._turn_budget:
            return "stalled"
        speed = self.turn.speed_pct if abs(err) > 15 else self.turn.slow_speed_pct
        return MotionIntent("LEFT" if err > 0 else "RIGHT", speed, "rotate")

    def _start_rotation(self, target_rel, now):
        err = abs(wrap_deg(target_rel - self._rel_yaw()))
        self._rot_origin = self._rel_yaw()
        self._turn_started = now
        self._turn_budget = self.turn.step_timeout_ms * max(1, math.ceil(err / self.turn.step_deg))

    # ----------------------------------------------------------------- step
    def step(self, observation, detections, camera_health="ok", *, frame_ms=None, observation_ms=None):
        if self.state not in ACTIVE_STATES:
            return MissionUpdate(self.state, STOP, self.reason)
        now, c, o = self.clock_ms(), self.c, observation
        self._obs = o

        # 1. freshness (Pi clock for frames/observations; never node vs Pi)
        if camera_health not in ("ok", "low_light"):
            name = str(camera_health)
            return self._out("FAULT", name if name.startswith("camera") else f"camera_{name}")
        if frame_ms is not None and now - frame_ms > c.frame_max_age_ms:
            return self._out("FAULT", "camera_stale")
        if observation_ms is not None and now - observation_ms > c.max_observation_age_ms:
            return self._out("FAULT", "observation_stale")
        for s in (o.distance, o.motion, o.light, o.obstacle):
            if not s.valid and s.reason in COMM_REASONS:
                return self._out("FAULT", f"comm_{s.reason}")

        # 2. local safety (overrides everything below)
        self.yaw.update(o.motion)
        if self.yaw.time_reversed:
            return self._out("FAULT", "imu_time_reversed")
        m = o.motion.value if o.motion.valid else None
        if m is not None and m.roll_deg is not None and m.pitch_deg is not None and max(
                abs(m.roll_deg), abs(m.pitch_deg)) > c.max_tilt_deg:
            self.safety_interventions += 1
            return self._out("EMERGENCY_STOP", "tilt_exceeded")
        if m is not None and self.state in ("MOVING", "TURNING", "SCANNING", "RECOVERY") and math.hypot(
                m.accel_ms2[0], m.accel_ms2[1]) > c.bump_accel_ms2:
            self.safety_interventions += 1
            self._retreat_target = None  # never resume a rotation that just made contact
            self._decide("bump")
            return self._no_progress("bump", now)
        invalid = None
        if not o.distance.valid and o.distance.reason != "out_of_range":
            invalid = "distance"
        elif not o.motion.valid or m is None or m.roll_deg is None or m.pitch_deg is None:
            invalid = "motion"
        elif not o.obstacle.valid:
            invalid = "obstacle"
        if invalid:
            if self._hold_since is None:
                self._hold_since = now
                self.safety_interventions += 1
            if now - self._hold_since >= c.sensor_grace_ms:
                return self._out("FAULT", f"sensor_invalid:{invalid}")
            if self.state == "ARMING":
                self._arm_since = None
                return self._out("ARMING", f"sensor_hold:{invalid}")
            return self._out("OBSTACLE_STOP", f"sensor_hold:{invalid}")
        self._hold_since = None
        if now - self.started_ms >= c.search_timeout_ms:
            return self._out("SEARCH_TIMEOUT", "search_time_exhausted")

        # 3. vision reliability and candidates
        if camera_health == "low_light":
            if self._low_light_since is None:
                self._low_light_since = now
            if now - self._low_light_since >= c.low_light_hold_ms:
                return self._out("INCOMPLETE", "visual_unreliable")
            state = self.state if self.state in ("ARMING", "TARGET_VERIFY") else "OBSTACLE_STOP"
            return self._out(state, "low_light_hold")
        self._low_light_since = None

        if self.state == "ARMING":
            if self._arm_since is None:
                self._arm_since = now
            if now - self._arm_since < c.arm_settle_ms:
                return self._out("ARMING", "settling")
            self._set("EXPLORING", "armed")
        stamp = now if frame_ms is None else frame_ms
        if self.state == "TARGET_VERIFY":
            return self._verify(detections, now, stamp)
        if now >= self._cooldown_until and any(
                d.valid and d.label == self.target and d.confidence >= c.candidate_confidence
                for d in detections):
            self.confirmations = {}
            self._verify_started = now
            self._set("TARGET_VERIFY", "candidate")
            self._decide("candidate")
            return self._verify(detections, now, stamp)

        # 4. navigation
        handler = {"EXPLORING": self._explore, "MOVING": self._move,
                   "OBSTACLE_STOP": self._obstacle_stop, "SCANNING": self._scan,
                   "SELECTING_DIRECTION": self._select, "TURNING": self._turning,
                   "RECOVERY": self._recovery}[self.state]
        return handler(o, now)

    # ------------------------------------------------------------- vision
    def _verify(self, detections, now, stamp):
        c = self.c
        for d in detections:
            if d.valid and d.label == self.target and d.confidence >= c.confirm_confidence:
                self.confirmations.setdefault(d.frame_id, stamp)
        self.confirmations = {f: t for f, t in self.confirmations.items()
                              if now - t <= c.confirm_window_ms}
        if len(self.confirmations) >= c.confirm_frames:
            self.confirmed_frames = tuple(sorted(self.confirmations))
            self._decide("target_confirmed")
            return self._out("MISSION_COMPLETE", "target_confirmed")
        if now - self._verify_started < c.verify_timeout_ms:
            return self._out("TARGET_VERIFY", "verifying")
        self.rejected_candidates += 1
        self._cooldown_until = now + c.rejected_cooldown_ms
        self.confirmations = {}
        self._decide("not_confirmed")
        return self._out("EXPLORING", "not_confirmed")

    # --------------------------------------------------------- navigation
    def _forward(self, o):
        d = o.distance
        if o.obstacle.value or (d.valid and d.value <= self.c.stop_mm):
            return "safety"
        if not d.valid:
            return "unknown"
        return d.value

    def _speed(self, o):
        slow = self._dark(o) or o.distance.value < self.c.slow_mm
        return self.c.slow_speed_pct if slow else self.c.speed_pct

    def _explore(self, o, now):
        f = self._forward(o)
        if f == "safety":
            self.safety_interventions += 1
            return self._out("OBSTACLE_STOP", "safety_stop")
        if f == "unknown" or f < self.c.clear_mm + self.c.admit_margin_mm:
            return self._out("OBSTACLE_STOP", "path_not_clear")
        self._segment_start = now
        self._stuck_ref = (now, f)
        self._last_forward = f
        self._last_arc_start = None  # translating invalidates previously swept arcs
        self._out("MOVING", "path_clear")
        return MissionUpdate(self.state, MotionIntent("FORWARD", self._speed(o), "path_clear"), self.reason)

    def _move(self, o, now):
        c = self.c
        f = self._forward(o)
        if f == "safety":
            self.safety_interventions += 1
            return self._out("OBSTACLE_STOP", "safety_stop")
        if f == "unknown":
            return self._out("OBSTACLE_STOP", "clearance_unknown")
        if f <= c.clear_mm:
            return self._out("OBSTACLE_STOP", "obstacle_ahead")
        last, self._last_forward = self._last_forward, f
        if last is not None and f - last > c.cone_exit_mm and last < c.clearance_cap_mm:
            return self._out("OBSTACLE_STOP", "cone_exit")  # nearest object slid out of the cone
        t0, d0 = self._stuck_ref
        if now - t0 >= c.stuck_window_ms:
            if f < 0.95 * c.sensor_max_mm and d0 - f < c.stuck_min_progress_mm:
                return self._no_progress("stuck", now)
            self._consecutive_recoveries = 0  # real progress observed
            self._stuck_ref = (now, f)
        if now - self._segment_start >= c.segment_ms:
            return self._begin_scan(c.scan_headings_deg, "stop_and_scan", now)
        return MissionUpdate(self.state, MotionIntent("FORWARD", self._speed(o), "path_clear"), self.reason)

    def _obstacle_stop(self, o, now):
        if now - self._since < self.c.settle_ms:
            return self._out("OBSTACLE_STOP", self.reason)
        if self.turn.commissioned and self._turn_clear(o):
            return self._begin_scan(self.c.scan_headings_deg, "scan_alternatives", now)
        return self._no_progress("forward_blocked", now)

    def _begin_scan(self, headings, reason, now):
        self._frame_yaw = self.yaw.yaw_deg
        self._plan = tuple(headings) if self.turn.commissioned else (0,)
        self._idx, self._phase, self._readings = 0, "rotate", []
        self._recovery_scan = reason == "recovery_scan"
        self._blocked_since = None
        self._start_rotation(self._plan[0], now)
        self.scans += 1
        return self._out("SCANNING", reason)

    def _scan(self, o, now):
        if self._phase == "rotate":
            intent = self._rotate(self._plan[self._idx], now)
            if intent == "stalled":
                return self._no_progress("turn_stalled", now)
            if intent is not None:
                if not self._turn_clear(o):
                    return self._turn_blocked(intent, now)
                return MissionUpdate(self.state, intent, self.reason)
            self._last_arc_start = self._rot_origin
            self._phase, self._settle_since = "settle", now
            return self._out("SCANNING", self.reason)
        if now - self._settle_since < self.c.settle_ms:
            return self._out("SCANNING", self.reason)
        d = o.distance
        self._readings.append(HeadingReading(
            rel_deg=self._plan[self._idx], distance_mm=d.value if d.valid else None, valid=d.valid,
            reason=d.reason, blocked=bool(o.obstacle.value), dark=self._dark(o)))
        self._idx += 1
        if self._idx >= len(self._plan):
            return self._out("SELECTING_DIRECTION", "scan_complete")
        self._phase = "rotate"
        self._start_rotation(self._plan[self._idx], now)
        return self._out("SCANNING", self.reason)

    def _select(self, o, now):
        boost = self.c.max_random_weight if (self.history.oscillating() or self._recovery_scan) else None
        best, scores = self.scorer.select(self._readings, self.history, self._frame_yaw,
                                          current_rel_deg=self._rel_yaw(), random_weight=boost)
        ranked = tuple(sorted(scores.items()))
        if best is None:
            self._readings_scores = ranked
            return self._no_progress("no_admissible_heading", now)
        self._decide("heading_selected", best.rel_deg, ranked)
        self.history.record(self._frame_yaw + best.rel_deg)
        self._target_rel = best.rel_deg
        self._start_rotation(best.rel_deg, now)
        return self._out("TURNING", "heading_selected")

    def _turning(self, o, now):
        intent = self._rotate(self._target_rel, now)
        if intent == "stalled":
            return self._no_progress("turn_stalled", now)
        if intent is None:
            self._last_arc_start = self._rot_origin
            return self._out("EXPLORING", "heading_reached")
        if not self._turn_clear(o):
            return self._turn_blocked(intent, now)
        return MissionUpdate(self.state, intent, self.reason)

    def _turn_blocked(self, intent, now):
        """Rotation became unsafe. Only reversing the arc just swept (seen clear) is allowed."""
        self.safety_interventions += 1
        self._recovery_dir = -1 if intent.action == "LEFT" else 1
        here = self._rel_yaw()
        target = None
        if abs(wrap_deg(self._rot_origin - here)) > self.turn.tolerance_deg:
            target = self._rot_origin
        elif self._last_arc_start is not None and abs(
                wrap_deg(self._last_arc_start - here)) > self.turn.tolerance_deg:
            target = self._last_arc_start
        if target is not None:
            self._retreat_target = target
            self._retreat_started = now
            self._retreat_budget = self._turn_budget
            self._decide("turn_blocked")
            return self._out("RECOVERY", "turn_blocked_retreat")
        return self._no_progress("turn_blocked", now)

    def _recovery(self, o, now):
        if now - self._since < self.c.settle_ms:
            return self._out("RECOVERY", self.reason)
        if self._retreat_target is not None:
            err = wrap_deg(self._retreat_target - self._rel_yaw())
            if abs(err) > self.turn.tolerance_deg:
                if not o.motion.valid or now - self._retreat_started > self._retreat_budget:
                    self._retreat_target = None
                    return self._out("INCOMPLETE", "turn_clearance_not_established")
                if not self._turn_clear(o):  # something entered the arc or the front: hold, never push on
                    self._retreat_target = None
                    self.safety_interventions += 1
                    return self._no_progress("retreat_blocked", now)
                speed = self.turn.speed_pct if abs(err) > 15 else self.turn.slow_speed_pct
                return MissionUpdate(self.state, MotionIntent("LEFT" if err > 0 else "RIGHT", speed,
                                                              "retreat_swept_arc"), self.reason)
            self._retreat_target = self._last_arc_start = None  # partial scan: rescan the other way
            return self._no_progress("turn_blocked", now)
        plan = tuple(self._recovery_dir * h for h in self.c.recovery_headings_deg)
        return self._begin_scan(plan, "recovery_scan", now)

    def _no_progress(self, reason, now):
        self._decide(reason)
        if not self.turn.commissioned:
            return self._out("INCOMPLETE", "forward_blocked_turning_not_commissioned")
        if not self._turn_clear(self._obs):
            if self._blocked_since is None:
                self._blocked_since = now
            if now - self._blocked_since < self.c.blocked_wait_ms:
                return self._out("OBSTACLE_STOP", "waiting_for_clearance")
            return self._out("INCOMPLETE", "turn_clearance_not_established")
        self._blocked_since = None
        if self._consecutive_recoveries >= self.c.max_recoveries:
            return self._out("INCOMPLETE", "no_admissible_direction")
        self.recoveries += 1
        self._consecutive_recoveries += 1
        return self._out("RECOVERY", reason)
