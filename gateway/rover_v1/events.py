"""Map validated v1 frames and Pi-side events onto rover/v1 MQTT payloads (IF-14).

Topic names and field sets come from shared/rover_v1/mqtt-topics.json. Every
payload carries device_id, event_id, received_utc_ms and simulated; serial-origin
payloads also keep the node's boot_id/seq/uptime_ms. Invalid samples stay null.
There is no command topic: motion commands never travel over MQTT in v1.
Legacy rover/... topics are not produced or modified here.
"""
import json
from pathlib import Path

CONTRACT_PATH = Path(__file__).resolve().parents[2] / "shared/rover_v1/mqtt-topics.json"
CONTRACT = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
TOPICS = CONTRACT["topics"]
COMMON = CONTRACT["common_fields"]
NODE_SAMPLE_TOPICS = {
    "distance": ("rover/v1/node/distance", "distance_mm"),
    "light": ("rover/v1/node/light", "light_raw"),
    "obstacle": ("rover/v1/node/obstacle", "detected"),
}
MOTION_TOPIC = "rover/v1/node/motion"
STATUS_TOPIC = "rover/v1/control/status"
HEARTBEAT_TOPIC = "rover/v1/device/heartbeat"
SERIAL_TOPICS = {t for t, spec in TOPICS.items() if spec["publisher"] == "serial_bridge"}
QOS0 = {t for t in TOPICS if t.startswith("rover/v1/node/")} | {HEARTBEAT_TOPIC}

assert not any("command" in t for t in TOPICS), "v1 must not define MQTT command topics"


class EventMapper:
    def __init__(self, utc_ms, event_id, simulated_link=False):
        self.utc_ms, self.event_id, self.simulated_link = utc_ms, event_id, simulated_link

    def _common(self, device_id, simulated):
        return {"device_id": device_id, "event_id": self.event_id(),
                "received_utc_ms": self.utc_ms(), "simulated": bool(simulated)}

    def _serial(self, frame, simulated, values):
        payload = {**self._common(frame["device_id"], simulated or self.simulated_link),
                   "boot_id": frame["boot_id"], "seq": frame["seq"],
                   "uptime_ms": frame["uptime_ms"], **values}
        return payload

    def from_frame(self, frame):
        kind = frame.get("type")
        if kind == "telemetry":
            return self._telemetry(frame)
        if kind == "status":
            values = {k: frame[k] for k in ("command_id", "actual_action", "motor_enabled",
                                            "accepted", "reason")}
            return [(STATUS_TOPIC, self._serial(frame, False, values))]
        if kind == "hello":
            values = {"connected": True}
            return [(HEARTBEAT_TOPIC, self._serial(frame, False, values))]
        raise ValueError(f"not_a_node_frame:{kind}")

    def _telemetry(self, frame):
        events, sim = [], frame["simulated"]
        for name, sample in frame["samples"].items():
            meta = {"valid": sample["valid"], "sample_ms": sample["sample_ms"],
                    "reason": sample["reason"]}
            if name == "motion":
                fields = [f for f in TOPICS[MOTION_TOPIC]["fields"] if f not in meta]
                value = sample["value"] or {}
                values = {f: value.get(f) for f in fields}
                events.append((MOTION_TOPIC, self._serial(frame, sim, {**values, **meta})))
            else:
                topic, field = NODE_SAMPLE_TOPICS[name]
                events.append((topic, self._serial(frame, sim, {field: sample["value"], **meta})))
        order = list(TOPICS)
        return sorted(events, key=lambda e: order.index(e[0]))

    def link_lost(self, device_id, boot_id):
        payload = {**self._common(device_id, self.simulated_link), "boot_id": boot_id,
                   "seq": None, "uptime_ms": None, "connected": False}
        return HEARTBEAT_TOPIC, payload

    def gateway_event(self, topic, device_id, values, simulated):
        if topic not in TOPICS or topic in SERIAL_TOPICS:
            raise ValueError(f"not_a_gateway_topic:{topic}")
        if set(values) != set(TOPICS[topic]["fields"]):
            raise ValueError("fields_do_not_match_contract")
        return topic, {**self._common(device_id, simulated), **values}


class FakeEventBus:
    simulated = True

    def __init__(self):
        self.messages = []

    def publish(self, topic, payload, *, qos=0, retain=False):
        self.messages.append({"topic": topic, "payload": payload, "qos": qos, "retain": retain})


class EventPublisher:
    """QoS 0 for high-rate node telemetry/heartbeat, QoS 1 for events. Never retained."""

    def __init__(self, bus):
        self.bus = bus

    def publish(self, topic, payload):
        if topic not in TOPICS:
            raise ValueError(f"unknown_topic:{topic}")
        self.bus.publish(topic, payload, qos=0 if topic in QOS0 else 1, retain=False)
