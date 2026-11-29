"""Pi gateway adapters: BMP280 (IF-07), KY-022 IR (IF-08), camera (IF-09).

Domain logic only; drivers and clocks are injected. Real drivers (smbus/Adafruit,
gpio-ir/lirc, Picamera2) must be wrapped by thin classes exposing the small
methods used here. Fakes carry `simulated = True` and are never a live fallback.
"""
import math

from .interfaces import Environment, Frame, IRCode, Sample

# Physical plausibility bounds of the BMP280 datasheet operating range.
PRESSURE_PA_RANGE = (30000.0, 110000.0)
TEMPERATURE_C_RANGE = (-40.0, 85.0)
TARGETS = ("green_circle", "red_triangle", "blue_square", "bottle")


# ---------------------------------------------------------------- BMP280
class Bmp280Adapter:
    """Wraps a driver whose read() returns (temperature_c, pressure_pa)."""
    simulated = False

    def __init__(self, driver, clock_ms):
        self.driver, self.clock_ms = driver, clock_ms

    def read(self):
        now = self.clock_ms()
        try:
            temperature_c, pressure_pa = self.driver.read()
        except (OSError, RuntimeError):
            return Sample(None, False, now, "disconnected")
        t, p = float(temperature_c), float(pressure_pa)
        if not (math.isfinite(t) and math.isfinite(p)
                and TEMPERATURE_C_RANGE[0] <= t <= TEMPERATURE_C_RANGE[1]
                and PRESSURE_PA_RANGE[0] <= p <= PRESSURE_PA_RANGE[1]):
            return Sample(None, False, now, "out_of_range")
        return Sample(Environment(temperature_c=t, pressure_hpa=p / 100.0), True, now)

    @staticmethod
    def event(sample):
        """Payload for rover/v1/gateway/environment."""
        if not sample.valid:
            return {"temperature_c": None, "pressure_hpa": None, "valid": False}
        return {"temperature_c": sample.value.temperature_c,
                "pressure_hpa": sample.value.pressure_hpa, "valid": True}


class FakeEnvironmentSensor:
    """Scripted (temperature_c, pressure_hpa) readings; invalid once exhausted."""
    simulated = True

    def __init__(self, readings, clock_ms):
        self._readings, self.clock_ms = list(readings), clock_ms

    def read(self):
        now = self.clock_ms()
        if not self._readings:
            return Sample(None, False, now, "no_data")
        t, p = self._readings.pop(0)
        return Sample(Environment(temperature_c=t, pressure_hpa=p), True, now)


# ---------------------------------------------------------------- KY-022 IR
class KeymapError(ValueError):
    pass


ACTIONS = {"select_" + t for t in TARGETS} | {"start", "stop", "reset"}
OPTIONAL_ACTIONS = {"reset", "select_bottle"}  # bottle search added later; existing keymaps stay valid


def load_keymap(config):
    """Validate an explicit keymap captured from the real remote.

    No defaults: actual key codes must be read from the physical remote first.
    """
    if not isinstance(config, dict):
        raise KeymapError("keymap_required")
    try:
        protocol, address, keys = str(config["protocol"]), int(config["address"]), config["keys"]
    except (KeyError, TypeError, ValueError) as exc:
        raise KeymapError("keymap_fields") from exc
    parsed = {}
    for code, action in keys.items():
        if action not in ACTIONS:
            raise KeymapError(f"unknown_action:{action}")
        parsed[int(code, 0)] = action
    values = list(parsed.values())
    for action in ACTIONS - OPTIONAL_ACTIONS:
        if action not in values:
            raise KeymapError(f"missing_action:{action}")
    for action in ACTIONS - {"stop"}:
        if values.count(action) > 1:
            raise KeymapError(f"duplicate_action:{action}")
    return {"protocol": protocol, "address": address, "keys": parsed}


class IRMissionDecoder:
    def __init__(self, keymap):
        self.keymap = keymap

    def decode(self, code):
        km = self.keymap
        action = None
        if code.protocol == km["protocol"] and code.address == km["address"]:
            action = km["keys"].get(code.command)
        if action is None:
            return {"event": "unknown", "target_class": None}
        if action == "stop":
            return {"event": "stop", "target_class": None}  # repeats of STOP still stop
        if code.repeat:
            return {"event": "repeat", "target_class": None}  # held keys never re-trigger
        if action.startswith("select_"):
            return {"event": "select", "target_class": action[len("select_"):]}
        return {"event": action, "target_class": None}

    def event(self, code):
        """Payload for rover/v1/gateway/ir."""
        return {"protocol": code.protocol, "address": code.address, "command": code.command,
                "repeat": code.repeat, **self.decode(code)}


class FakeIRReceiver:
    simulated = True

    def __init__(self, codes):
        self._codes = list(codes)

    def poll(self):
        return self._codes.pop(0) if self._codes else None


# ---------------------------------------------------------------- camera
def _check_frame(frame):
    if len(frame.rgb888) != frame.width * frame.height * 3:
        raise ValueError("frame_size_mismatch")
    return frame


class ReplayCamera:
    """Replays recorded frames; raises IOError when exhausted (camera lost)."""
    simulated = True

    def __init__(self, frames):
        self._frames = list(frames)

    def capture(self):
        if not self._frames:
            raise IOError("replay_exhausted")
        return _check_frame(self._frames.pop(0))

    def close(self):
        self._frames.clear()


class FakeCamera:
    """Blank RGB888 frames stamped with an injected monotonic clock."""
    simulated = True

    def __init__(self, width, height, clock, fill=b"\x00\x00\x00"):
        self.width, self.height, self.clock, self.fill = width, height, clock, fill
        self._next_id = 1

    def capture(self):
        frame = Frame(frame_id=self._next_id, captured_ms=self.clock(), width=self.width,
                      height=self.height, rgb888=self.fill * (self.width * self.height))
        self._next_id += 1
        return frame

    def close(self):
        pass


class CameraMonitor:
    """Tracks freshness of accepted frames on the Pi's monotonic clock."""

    def __init__(self, max_age_ms, clock):
        self.max_age_ms, self.clock = max_age_ms, clock
        self.last = None
        self.error = None

    def accept(self, frame):
        if self.last and (frame.frame_id <= self.last.frame_id
                          or frame.captured_ms < self.last.captured_ms):
            return False
        self.last, self.error = frame, None
        return True

    def failed(self, reason):
        self.error = reason

    def health(self):
        if self.error:
            return self.error
        if self.last is None:
            return "no_frame"
        if self.clock() - self.last.captured_ms >= self.max_age_ms:
            return "stale"
        return "ok"
