"""Simulated ESP32 node behind a SerialTransport (labelled simulated; never a live fallback).

Emits v1 `hello`/`telemetry` NDJSON on a node clock and answers `arm`/`drive`/
`stop` with `status` frames decided by `safety_reference.Gate` (the pure test
oracle, not firmware). A 1-D corridor gives a distance that shrinks while the
oracle reports FORWARD. Used by service tests and the MQTT E2E harness only.
"""
from .safety_reference import Gate
from .serial_contract import ContractError, LineDecoder, encode

ACCEPTED = {"armed_no_motion": "armed_no_motion", "accepted_reference_only": "accepted",
            "operator_stop": "operator_stop"}


class SimulatedNodeTransport:
    simulated = True

    def __init__(self, clock_ms, *, device_id="rover01", boot_id="sim-boot-1",
                 start_mm=1500, wall_mm=0, mm_per_s_at_100pct=600, period_ms=100,
                 emit=True):
        self.clock_ms, self.device_id, self.boot_id = clock_ms, device_id, boot_id
        self.position_mm, self.wall_mm = 0.0, wall_mm + start_mm
        self.mm_per_s, self.period_ms = mm_per_s_at_100pct, period_ms
        self.emit = emit                      # set False to simulate a silent/unplugged node
        self.gate = Gate(boot_id)
        self.decoder = LineDecoder()
        self.seq = 0
        self.speed_pct = 0
        self._out = bytearray()
        self._last_emit = None
        self._last_motion = clock_ms()
        self.commands = []                    # decoded commands received (for tests)
        self.closed = False
        self._queue(self._frame("hello", clock_ms(), motor_enabled=False))

    # ----------------------------------------------------------------- frames
    def _frame(self, kind, now, **fields):
        # One clock reading per operation: a second read could be later than the `now`
        # given to the oracle and make the frame look like it came from the future.
        self.seq += 1
        return {"v": 1, "device_id": self.device_id, "boot_id": self.boot_id, "seq": self.seq,
                "uptime_ms": now, "type": kind, **fields}

    def _queue(self, frame):
        self._out += encode(frame)

    def distance_mm(self):
        return max(0, int(self.wall_mm - self.position_mm))

    def _advance(self, now):
        dt = now - self._last_motion
        self._last_motion = now
        if self.gate.action == "FORWARD":
            self.position_mm += self.mm_per_s * self.speed_pct / 100 * dt / 1000

    def _telemetry(self, now):
        def s(value):
            return {"valid": True, "sample_ms": now, "value": value, "reason": None}
        motion = {"accel_x_ms2": 0.0, "accel_y_ms2": 0.0, "accel_z_ms2": 9.81,
                  "gyro_x_rad_s": 0.0, "gyro_y_rad_s": 0.0, "gyro_z_rad_s": 0.0,
                  "roll_deg": 0.0, "pitch_deg": 0.0}
        d = self.distance_mm()
        frame = self._frame("telemetry", now, simulated=True, samples={
            "distance": s(d), "motion": s(motion), "light": s(1400),
            "obstacle": s(d < 80)})
        self.gate.observe(frame, now)
        return frame

    def _status(self, command, result, now):
        accepted = result in ACCEPTED
        if self.gate.action == "STOP":
            self.speed_pct = 0
        return self._frame("status", now, command_id=command.get("command_id"),
                           session_id=self.gate.session, accepted=accepted,
                           actual_action=self.gate.action,
                           motor_enabled=self.gate.action != "STOP",
                           reason=ACCEPTED.get(result, result))

    # ------------------------------------------------------- SerialTransport
    def read(self, max_bytes, timeout_s):
        if self.closed:
            raise OSError("closed")
        now = self.clock_ms()
        self._advance(now)
        self.gate.tick(now)
        if self.gate.action == "STOP":
            self.speed_pct = 0
        if self.emit and (self._last_emit is None or now - self._last_emit >= self.period_ms):
            self._last_emit = now
            self._queue(self._telemetry(now))
        data, self._out = bytes(self._out[:max_bytes]), self._out[max_bytes:]
        return data

    def write(self, frame):
        if self.closed:
            raise OSError("closed")
        now = self.clock_ms()
        self._advance(now)
        try:
            commands, errors = self.decoder.feed(frame)
        except ContractError:
            commands, errors = [], ["malformed"]
        for _ in errors:
            self.gate.stop("malformed")
            self.speed_pct = 0
            self._queue(self._frame("status", now, command_id=None, session_id=None, accepted=False,
                                    actual_action="STOP", motor_enabled=False, reason="malformed"))
        for command in commands:
            self.commands.append(command)
            result = self.gate.receive(command, now)
            if result == "accepted_reference_only":
                self.speed_pct = command["speed_pct"]
            self._queue(self._status(command, result, now))

    def close(self):
        self.closed = True
