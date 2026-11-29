"""Proposed ports: concrete Pi/ESP32 adapters must satisfy these contracts.
No imports of GPIO, Picamera2, serial, MQTT, or ML runtimes in the core.
Monotonic time fields belong to the producing process; never compare clocks across boards.
"""
from dataclasses import dataclass
from typing import Generic, Literal, Protocol, TypeVar

T = TypeVar("T")
Target = Literal["green_circle", "red_triangle", "blue_square", "bottle"]
Label = Literal["green_circle", "red_triangle", "blue_square", "bottle", "unknown"]
Action = Literal["STOP", "FORWARD", "LEFT", "RIGHT", "REVERSE"]
MissionState = Literal["IDLE", "READY", "EXPLORE", "VERIFY", "FOUND", "BLOCKED", "FAULT", "STOPPED"]
NavState = Literal["IDLE", "ARMING", "EXPLORING", "SCANNING", "SELECTING_DIRECTION", "TURNING", "MOVING",
                   "OBSTACLE_STOP", "RECOVERY", "TARGET_VERIFY", "MISSION_COMPLETE", "SEARCH_TIMEOUT",
                   "INCOMPLETE", "FAULT", "EMERGENCY_STOP"]  # reactive search v1b (navigation.py)

@dataclass(frozen=True)
class Sample(Generic[T]):
    value: T | None
    valid: bool
    sampled_ms: int
    reason: str | None = None

@dataclass(frozen=True)
class Motion:
    accel_ms2: tuple[float, float, float]
    gyro_rad_s: tuple[float, float, float]
    roll_deg: float | None
    pitch_deg: float | None

@dataclass(frozen=True)
class Environment:
    temperature_c: float
    pressure_hpa: float

@dataclass(frozen=True)
class IRCode:
    protocol: str
    address: int
    command: int
    repeat: bool

@dataclass(frozen=True)
class Frame:
    frame_id: int
    captured_ms: int
    width: int
    height: int
    rgb888: bytes

@dataclass(frozen=True)
class Candidate:
    frame_id: int
    bbox_xyxy: tuple[int, int, int, int]
    rgb64: bytes  # RGB uint8 64*64*3, not normalized tensors

@dataclass(frozen=True)
class Detection:
    frame_id: int
    label: Label
    confidence: float  # 0..1, not measured accuracy
    bbox_xyxy: tuple[int, int, int, int]
    inference_ms: float
    valid: bool

@dataclass(frozen=True)
class Observation:
    distance: Sample[int]
    motion: Sample[Motion]
    light: Sample[int]
    obstacle: Sample[bool]
    # Legacy maze-era field; unused by reactive navigation (no junctions in v1b). Kept for compatibility.
    junction_id: str | None = None

@dataclass(frozen=True)
class MotionIntent:
    action: Action
    speed_pct: int
    reason: str

@dataclass(frozen=True)
class MissionUpdate:
    state: MissionState | NavState
    intent: MotionIntent
    reason: str

class DistanceSensor(Protocol):  # VL53L0X
    def read(self) -> Sample[int]: ...  # mm
class IMUSensor(Protocol):  # MPU6050
    def read(self) -> Sample[Motion]: ...
class LightSensor(Protocol):  # KY-018
    def read(self) -> Sample[int]: ...  # raw ADC; calibrate polarity/range
class ObstacleSensor(Protocol):  # KY-032
    def read(self) -> Sample[bool]: ...  # True = blocked
class EnvironmentSensor(Protocol):  # BMP280
    def read(self) -> Sample[Environment]: ...
class IRReceiver(Protocol):  # KY-022
    def poll(self) -> IRCode | None: ...
class Camera(Protocol):
    def capture(self) -> Frame: ...
    def close(self) -> None: ...
class CandidateExtractor(Protocol):
    def extract(self, frame: Frame) -> tuple[Candidate, ...]: ...
class SymbolClassifier(Protocol):
    def classify(self, candidate: Candidate) -> Detection: ...
class Navigator(Protocol):
    def decide(self, observation: Observation) -> MotionIntent: ...
class MissionManager(Protocol):
    def select(self, target: Target) -> None: ...
    def start(self) -> None: ...
    def step(self, observation: Observation, detections: tuple[Detection, ...]) -> MissionUpdate: ...
    def stop(self) -> None: ...
class SerialTransport(Protocol):
    def read(self, max_bytes: int, timeout_s: float) -> bytes: ...
    def write(self, frame: bytes) -> None: ...
    def close(self) -> None: ...
class EventBus(Protocol):
    def publish(self, topic: str, payload: dict, *, qos: int = 0, retain: bool = False) -> None: ...
class CloudSink(Protocol):
    def enqueue(self, device_id: str, event_id: str, utc_ms: int, values: dict) -> None: ...
