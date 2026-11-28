"""Bounded NDJSON wire codec. This module does not own or open a serial port."""
import json
import math
from pathlib import Path
from jsonschema import Draft202012Validator

MAX_LINE_BYTES = 2048  # excludes LF, includes optional CR
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "shared/rover_v1/serial.schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = Draft202012Validator(SCHEMA)

class ContractError(ValueError):
    pass

def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError("duplicate_key")
        result[key] = value
    return result

def _constant(value):
    raise ContractError("non_finite_number")

def _finite(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ContractError("non_finite_number")
    if isinstance(value, dict):
        for v in value.values(): _finite(v)
    if isinstance(value, list):
        for v in value: _finite(v)

def validate(message):
    try:
        _finite(message)
        error = next(VALIDATOR.iter_errors(message), None)
    except (RecursionError, OverflowError) as exc:
        raise ContractError("invalid_structure") from exc
    if error is not None:
        raise ContractError("schema_violation")
    # JSON Schema regards 1.0 as an integer. Require actual integer tokens for
    # protocol counters, times, version, PWM percent and raw ADC/range.
    for name in ("v", "seq", "uptime_ms", "observed_seq", "ttl_ms", "speed_pct"):
        if name in message and type(message[name]) is not int:
            raise ContractError("integer_required")
    if message["type"] == "telemetry":
        for name, sample in message["samples"].items():
            if type(sample["sample_ms"]) is not int:
                raise ContractError("integer_required")
            if sample["sample_ms"] > message["uptime_ms"]:
                raise ContractError("sample_from_future")
            if name in ("distance", "light") and sample["valid"] and type(sample["value"]) is not int:
                raise ContractError("integer_required")
    if message["type"] == "status":
        if (message["actual_action"] == "STOP") == message["motor_enabled"]:
            raise ContractError("inconsistent_motor_status")
        if message["motor_enabled"] and not message["session_id"]:
            raise ContractError("unarmed_motor_status")
    return message

def encode(message):
    validate(message)
    try:
        data = json.dumps(message, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ContractError("not_json") from exc
    if len(data) > MAX_LINE_BYTES:
        raise ContractError("oversize_line")
    return data + b"\n"

def decode_line(line):
    if len(line) > MAX_LINE_BYTES:
        raise ContractError("oversize_line")
    try:
        return validate(json.loads(line.decode("utf-8"), object_pairs_hook=_pairs,
                                   parse_constant=_constant))
    except ContractError:
        raise
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ContractError("invalid_json") from exc

class LineDecoder:
    """Accept partial chunks; discard an oversize frame until its next LF."""
    def __init__(self):
        self.buffer = bytearray()
        self.discard = False

    def feed(self, chunk):
        frames, errors = [], []
        for byte in chunk:
            if byte == 10:
                if not self.discard:
                    try:
                        frames.append(decode_line(bytes(self.buffer)))
                    except ContractError as exc:
                        errors.append(str(exc))
                self.buffer.clear()
                self.discard = False
            elif not self.discard:
                if len(self.buffer) == MAX_LINE_BYTES:
                    self.buffer.clear()
                    self.discard = True
                    errors.append("oversize_line")
                else:
                    self.buffer.append(byte)
        return frames, errors
