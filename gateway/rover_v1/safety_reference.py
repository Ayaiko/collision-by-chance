"""Pure reference oracle for v1 firmware tests. NOT a physical motor controller.
No GPIO. Monotonic now_ms comes from a single node clock.
"""
from copy import deepcopy
from .serial_contract import validate, ContractError

class Gate:
    def __init__(self, boot_id, *, stale_ms=300, stop_mm=350, max_speed_pct=25):
        self.boot_id = boot_id
        self.stale_ms, self.stop_mm, self.max_speed_pct = stale_ms, stop_mm, max_speed_pct
        self.session = None
        self.used_sessions = set()
        self.deadline = None
        self.last_seq = 0
        self.sample = None
        self.recent = {}
        self.arm_after_seq = 0
        self.action = "STOP"

    def stop(self, reason):
        if self.sample:
            self.arm_after_seq = self.sample["seq"]
        self.action, self.session, self.deadline = "STOP", None, None
        return reason

    def observe(self, message, now_ms):
        validate(message)
        if message["type"] != "telemetry" or message["boot_id"] != self.boot_id:
            raise ContractError("wrong_observation")
        if message["uptime_ms"] > now_ms:
            raise ContractError("observation_from_future")
        if self.sample and message["seq"] <= self.sample["seq"]:
            raise ContractError("old_observation")
        self.sample = deepcopy(message)
        self.recent = {k: t for k, t in self.recent.items() if 0 <= now_ms - t < self.stale_ms}
        self.recent[message["seq"]] = message["uptime_ms"]
        self.tick(now_ms)

    def _clear(self, now_ms):
        if self.sample is None:
            return False
        if self.sample["uptime_ms"] > now_ms or now_ms - self.sample["uptime_ms"] >= self.stale_ms:
            return False
        # IMU is also critical for initial safe movement; light is advisory.
        samples = self.sample["samples"]
        for name in ("distance", "obstacle", "motion"):
            s = samples[name]
            if not s["valid"] or not 0 <= now_ms - s["sample_ms"] < self.stale_ms:
                return False
        imu = samples["motion"]["value"]
        if any(imu[k] is None or abs(imu[k]) > 15 for k in ("roll_deg", "pitch_deg")):
            return False
        return samples["distance"]["value"] > self.stop_mm and not samples["obstacle"]["value"]

    def tick(self, now_ms):
        if self.session is not None:
            if self.deadline is None or now_ms >= self.deadline:
                return self.stop("lease_expired")
            if not self._clear(now_ms):
                return self.stop("unsafe_or_stale")
        return "ok"

    def receive(self, command, now_ms):
        # Malformed traffic is fail-closed. A valid STOP does not need a lease.
        try:
            validate(command)
        except ContractError:
            return self.stop("malformed")
        kind = command["type"]
        if kind == "stop": return self.stop("operator_stop")
        self.tick(now_ms)
        if kind not in ("arm", "drive"):
            return self.stop("unexpected_type")
        if command["boot_id"] != self.boot_id:
            return self.stop("wrong_boot")
        observed_at = self.recent.get(command["observed_seq"])
        if not self._clear(now_ms) or observed_at is None or not 0 <= now_ms - observed_at < self.stale_ms:
            return self.stop("unsafe_or_stale")
        if kind == "arm":
            if (self.session or command["session_id"] in self.used_sessions
                    or command["observed_seq"] <= self.arm_after_seq):
                return self.stop("invalid_session")
            self.session = command["session_id"]
            self.used_sessions.add(self.session)
            self.last_seq = command["seq"]
            self.deadline = now_ms + 300
            return "armed_no_motion"
        if self.session is None or command["session_id"] != self.session:
            return self.stop("invalid_session")
        if command["seq"] <= self.last_seq:
            return "old_input"  # no renewal
        # Only forward in the first bench policy. Turn/reverse need verified clearance.
        if command["action"] != "FORWARD" or command["speed_pct"] > self.max_speed_pct:
            return self.stop("movement_not_permitted")
        self.last_seq = command["seq"]
        self.deadline = now_ms + command["ttl_ms"]
        self.action = command["action"]
        return "accepted_reference_only"
