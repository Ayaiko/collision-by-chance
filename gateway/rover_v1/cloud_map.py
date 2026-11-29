"""Map rover/v1 MQTT payloads to ThingsBoard device telemetry (IF-15).

ThingsBoard stores one flat key space per device. Several v1 topics share
field names (`valid`, `reason`, `sample_ms`), so a field that appears in more
than one topic routed to the same device is renamed `<topic leaf>_<field>`
(e.g. `distance_valid`, `status_reason`); unique fields keep their contract
name. Derived from shared/rover_v1/mqtt-topics.json, so new topics are handled
automatically and tests catch any remaining collision.
"""
from collections import Counter

from .events import TOPICS

DEVICE_TOPICS = {
    "rover/v1/node/distance": "rover01",
    "rover/v1/node/motion": "rover01",
    "rover/v1/node/light": "rover01",
    "rover/v1/node/obstacle": "rover01",
    "rover/v1/control/status": "rover01",
    "rover/v1/device/heartbeat": "rover01",
    "rover/v1/gateway/environment": "gateway01",
    "rover/v1/gateway/ir": "gateway01",
    "rover/v1/ai/detection": "gateway01",
    "rover/v1/mission/status": "gateway01",
}
EXTRA_KEYS = ("simulated",)


def _collisions():
    out = {}
    for device in set(DEVICE_TOPICS.values()):
        counts = Counter(f for t, d in DEVICE_TOPICS.items() if d == device
                         for f in TOPICS[t]["fields"])
        out[device] = {f for f, n in counts.items() if n > 1}
    return out


_COLLIDING = _collisions()


def _key(topic, field):
    if field in _COLLIDING[DEVICE_TOPICS[topic]]:
        return f"{topic.rsplit('/', 1)[1]}_{field}"
    return field


def cloud_keys(topic):
    return [_key(topic, f) for f in TOPICS[topic]["fields"]] + list(EXTRA_KEYS)


def cloud_entry(topic, payload):
    """-> (device, event_id, utc_ms, values) for CloudSync.enqueue."""
    if topic not in DEVICE_TOPICS:
        raise ValueError(f"unknown_topic:{topic}")
    # ThingsBoard has no null: a missing reading is omitted (its *_valid/*_reason say why).
    values = {_key(topic, f): payload[f] for f in TOPICS[topic]["fields"]
              if payload.get(f) is not None}
    for extra in EXTRA_KEYS:
        values[extra] = bool(payload.get(extra, False))
    return DEVICE_TOPICS[topic], payload["event_id"], payload["received_utc_ms"], values
