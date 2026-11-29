"""Pi gateway service: one cooperative loop wiring the v1 components.

    serial bridge ──► EventMapper ──► EventPublisher (MQTT) ──► subscribers
         │                        └─► CloudSync (ThingsBoard, bounded)
    IR / BMP280 / camera+detector ──► same publish path
    observation + detections ──► MissionController ──► CommandOwner ──► bridge

Rules from docs/rover-v1-interfaces.md:
- the mission manager is the single in-process command owner; nothing arrives
  over MQTT or cloud;
- motion is off unless `allow_motion=True`, which live mode refuses in this slice
  (real motion needs operator authorization and bench evidence) — without it the
  service only ever sends STOP;
- live mode refuses any component labelled `simulated` (no silent mock fallback);
- telemetry freshness uses the Pi's own monotonic clock; stale or missing node
  data makes every sample invalid, so an active mission faults;
- MQTT/cloud errors are counted and never stop the loop.
"""
from .cloud_map import cloud_entry
from .events import TOPICS
from .interfaces import Motion, Observation, Sample
from .mission import MissionError
from .pi_adapters import Bmp280Adapter

IR_TOPIC = "rover/v1/gateway/ir"
ENV_TOPIC = "rover/v1/gateway/environment"
DETECTION_TOPIC = "rover/v1/ai/detection"
MISSION_TOPIC = "rover/v1/mission/status"
ACTIVE = ("EXPLORE", "VERIFY")
MAX_IR_PER_TICK = 8


class ServiceError(RuntimeError):
    pass


def _invalid(now, reason):
    return Sample(None, False, now, reason)


def observation_from(frame, fresh, now):
    """Node telemetry frame -> Observation (all invalid when missing or stale)."""
    if frame is None or not fresh:
        reason = "no_telemetry" if frame is None else "stale"
        return Observation(*(_invalid(now, reason) for _ in range(4)))
    s = frame["samples"]

    def sample(name, value):
        return Sample(value, s[name]["valid"], s[name]["sample_ms"], s[name]["reason"])

    m = s["motion"]["value"]
    motion = None if m is None else Motion(
        (m["accel_x_ms2"], m["accel_y_ms2"], m["accel_z_ms2"]),
        (m["gyro_x_rad_s"], m["gyro_y_rad_s"], m["gyro_z_rad_s"]), m["roll_deg"], m["pitch_deg"])
    return Observation(distance=sample("distance", s["distance"]["value"]),
                       motion=sample("motion", motion),
                       light=sample("light", s["light"]["value"]),
                       obstacle=sample("obstacle", s["obstacle"]["value"]))


class GatewayService:
    def __init__(self, *, bridge, publisher, mapper, cloud, mission, owner, clock_ms,
                 env_sensor=None, ir_receiver=None, ir_decoder=None, camera=None,
                 camera_monitor=None, detector=None, live=False, allow_motion=False,
                 telemetry_max_age_ms=300, env_period_ms=5000, flush_cloud=True,
                 gateway_device="gateway01", node_device="rover01"):
        if live and allow_motion:
            raise ServiceError("live_motion_requires_operator_authorized_bench_slice")
        components = {"transport": bridge.transport, "bus": getattr(publisher, "bus", None),
                      "env_sensor": env_sensor, "ir_receiver": ir_receiver, "camera": camera,
                      "detector": detector}
        if live:
            for name, part in components.items():
                if getattr(part, "simulated", False):
                    raise ServiceError(f"simulated_component_in_live_mode:{name}")
        if (ir_receiver is None) != (ir_decoder is None):
            raise ServiceError("ir_receiver_and_decoder_go_together")
        if (camera is None) != (camera_monitor is None):
            raise ServiceError("camera_and_monitor_go_together")
        self.bridge, self.publisher, self.mapper, self.cloud = bridge, publisher, mapper, cloud
        self.mission, self.owner, self.clock_ms = mission, owner, clock_ms
        self.env_sensor, self.ir_receiver, self.ir_decoder = env_sensor, ir_receiver, ir_decoder
        self.camera, self.camera_monitor, self.detector = camera, camera_monitor, detector
        self.allow_motion, self.telemetry_max_age_ms = allow_motion, telemetry_max_age_ms
        self.env_period_ms, self.flush_cloud = env_period_ms, flush_cloud
        self.gateway_device, self.node_device = gateway_device, node_device
        self._sim = {name: bool(getattr(p, "simulated", False)) for name, p in components.items()}
        self._last_env = None
        self._last_frame_ms = None
        self._published_status = None
        self._missions = 0
        self._driving = False
        self.stats = {"ticks": 0, "publish_errors": 0, "cloud_errors": 0, "serial_errors": 0,
                      "reboots": 0, "mission_errors": 0, "camera_errors": 0, "motion": {},
                      "stage_errors": {}}

    # ----------------------------------------------------------------- output
    def _emit(self, topic, payload):
        try:
            self.publisher.publish(topic, payload)
        except Exception:  # broker/network problems must not stop control
            self.stats["publish_errors"] += 1
        try:
            device, event_id, utc_ms, values = cloud_entry(topic, payload)
            self.cloud.enqueue(device, event_id, utc_ms, values, topic=topic)
        except Exception:
            self.stats["cloud_errors"] += 1

    def _gateway(self, topic, values, simulated):
        self._emit(*self.mapper.gateway_event(topic, self.gateway_device, values, simulated))

    def _command(self, action, speed_pct=0):
        result = self.owner.apply(action, speed_pct)
        self.stats["motion"][result] = self.stats["motion"].get(result, 0) + 1
        return result

    def _stop_motion(self):
        self._driving = False
        self._command("STOP")

    # ------------------------------------------------------------------- loop
    def _guard(self, stage, fn, *args, default=None):
        """Run one stage; an adapter/driver/serial failure is counted, never ends the loop."""
        try:
            return fn(*args)
        except Exception:
            errors = self.stats["stage_errors"]
            errors[stage] = errors.get(stage, 0) + 1
            return default

    def tick(self):
        self.stats["ticks"] += 1
        now = self.clock_ms()
        self._guard("serial", self._serial)
        self._guard("ir", self._ir)
        self._guard("environment", self._environment, now)
        detections = self._guard("vision", self._vision, now)
        if detections is None:
            detections = ()
            if self.camera_monitor is not None:
                self.camera_monitor.failed("vision_error")
        # Inference can take long enough to expire the serial observation.
        decision_ms = self.clock_ms()
        if self._guard("mission", self._mission, decision_ms, detections, default=False) is False:
            # A failure while commanding (e.g. serial write error) must still try to stop.
            self._guard("mission", self._stop_motion)
        if self.flush_cloud:  # runner sets False and uses cloud_sync.BackgroundFlusher
            self._guard("cloud", self.cloud.flush)

    def drain(self):
        """Read and publish pending node frames (e.g. the final STOP status on shutdown)."""
        self._serial()

    def _serial(self):
        for event in self.bridge.poll():
            kind = event[0]
            if kind == "frame":
                for topic, payload in self.mapper.from_frame(event[1]):
                    self._emit(topic, payload)
            elif kind == "link" and event[1] is False:
                self._emit(*self.mapper.link_lost(self.node_device, self.bridge.boot_id))
            elif kind == "reboot":
                self.stats["reboots"] += 1
            elif kind == "error":
                self.stats["serial_errors"] += 1

    def _ir(self):
        if self.ir_receiver is None:
            return
        for _ in range(MAX_IR_PER_TICK):
            code = self.ir_receiver.poll()
            if code is None:
                return
            event = self.ir_decoder.event(code)
            # The decoder also reports target_class; the IR topic contract carries only the
            # raw code + event (the selected target is published on mission/status).
            values = {f: event[f] for f in TOPICS[IR_TOPIC]["fields"]}
            self._gateway(IR_TOPIC, values, self._sim["ir_receiver"])
            if event["event"] == "stop":  # latch the mission before any I/O can fail
                self.mission.stop()
            try:
                if event["event"] == "stop":
                    self._stop_motion()
                elif event["event"] == "reset":
                    self.mission.reset()
                    self._stop_motion()
                elif event["event"] == "select":
                    self.mission.select(event["target_class"])
                elif event["event"] == "start":
                    self.mission.start()
                    self._missions += 1
            except MissionError:
                self.stats["mission_errors"] += 1

    def _environment(self, now):
        if self.env_sensor is None:
            return
        if self._last_env is not None and now - self._last_env < self.env_period_ms:
            return
        self._last_env = now
        sample = self.env_sensor.read()
        self._gateway(ENV_TOPIC, Bmp280Adapter.event(sample), self._sim["env_sensor"])

    def _vision(self, now):
        if self.camera is None:
            return ()
        try:
            frame = self.camera.capture()
        except (OSError, ValueError):
            self.camera_monitor.failed("camera_error")
            self.stats["camera_errors"] += 1
            return ()
        if not self.camera_monitor.accept(frame):
            return ()
        fps = None
        if self._last_frame_ms is not None and frame.captured_ms > self._last_frame_ms:
            fps = round(1000.0 / (frame.captured_ms - self._last_frame_ms), 2)
        self._last_frame_ms = frame.captured_ms
        if self.detector is None:
            return ()
        detections = tuple(self.detector(frame))
        sim = self._sim["camera"] or self._sim["detector"]
        for d in detections:
            self._gateway(DETECTION_TOPIC, {
                "frame_id": d.frame_id, "label": d.label, "confidence": d.confidence,
                "bbox_xyxy": list(d.bbox_xyxy), "inference_ms": d.inference_ms, "fps": fps,
                "valid": d.valid}, sim)
        return detections

    def _mission(self, now, detections):
        b = self.bridge
        fresh = (b.connected and b.latest_received_ms is not None
                 and now - b.latest_received_ms <= self.telemetry_max_age_ms)
        observation = observation_from(b.latest_telemetry, fresh, now)
        health = self.camera_monitor.health() if self.camera_monitor else "no_camera"
        update = self.mission.step(observation, detections, health)
        active = getattr(self.mission, "ACTIVE_STATES", ACTIVE)
        # Only FORWARD reaches the node; LEFT/RIGHT/REVERSE intents become STOP here because
        # the v1 serial gate is forward-only until turning is commissioned on hardware.
        if update.state in active and update.intent.action == "FORWARD" and self.allow_motion:
            self._driving = True
            self._command("FORWARD", update.intent.speed_pct)
        elif self._driving or (b.session_armed and update.state not in active):
            self._stop_motion()
        self._publish_status()
        return True

    def _publish_status(self):
        m = self.mission
        status = (m.state, m.reason, m.target)
        if status == self._published_status:
            return
        self._published_status = status
        mission_id = f"m{self._missions}" if self._missions else None
        self._gateway(MISSION_TOPIC, {"mission_id": mission_id, "state": m.state,
                                      "target_class": m.target, "reason": m.reason},
                      simulated=self._sim["transport"])
