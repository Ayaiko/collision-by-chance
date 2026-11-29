"""Real MQTT EventBus adapter for the local Mosquitto broker (IF-14).

Publish-only: the gateway never subscribes, so no motion command can arrive
over MQTT (v1 has no command topic). Network trouble never raises into the
serial/mission loop: QoS 0 telemetry is dropped while offline, QoS 1 events
go to paho's bounded queue, and failures are counted in `stats`.

The paho client is injected (see `paho_client`) so the logic is testable
without a broker; paho is imported lazily and only by `paho_client`.
"""
import json
import stat
from pathlib import Path

DEFAULT_PROFILE_PATH = Path.home() / ".config/rover-gateway/mqtt-v1.json"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
MQTT_ERR_NO_CONN = 4  # paho: not connected; QoS>0 messages stay queued for reconnect


class MqttConfigError(ValueError):
    pass


def paho_client(client_id):
    import paho.mqtt.client as mqtt  # lazy: optional dependency

    return mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                       client_id=client_id, protocol=mqtt.MQTTv311, clean_session=True)


def load_mqtt_profile(path=DEFAULT_PROFILE_PATH):
    """Read {host, port, username, password} from an owner-only JSON file."""
    path = Path(path)
    mode = path.stat().st_mode
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise MqttConfigError(f"insecure_permissions:{oct(stat.S_IMODE(mode))} (chmod 600 {path})")
    data = json.loads(path.read_text(encoding="utf-8"))
    try:
        profile = {"host": str(data["host"]), "port": int(data["port"]),
                   "username": str(data["username"]), "password": str(data["password"])}
    except (KeyError, TypeError, ValueError) as exc:
        raise MqttConfigError("profile_fields_host_port_username_password_required") from exc
    return profile


class MqttEventBus:
    simulated = False

    def __init__(self, client, *, host, port, username, password, keepalive=30,
                 allow_remote=False, max_queued=1000, max_inflight=20):
        if host not in LOOPBACK and not allow_remote:
            raise MqttConfigError("broker_must_be_loopback_unless_allow_remote")
        if not username or not password:
            raise MqttConfigError("broker_credentials_required")
        self.client, self.host, self.port = client, host, int(port)
        self.username, self._password, self.keepalive = username, password, keepalive
        self.max_queued, self.max_inflight = max_queued, max_inflight
        self.connected = False
        self._last_info = None
        self.stats = {"published": 0, "queued_offline": 0, "dropped_offline": 0, "dropped_error": 0,
                      "connects": 0, "disconnects": 0, "last_connect_rc": None}

    # --------------------------------------------------------------- lifecycle
    def start(self):
        c = self.client
        c.on_connect, c.on_disconnect = self._on_connect, self._on_disconnect
        c.username_pw_set(self.username, self._password)
        c.reconnect_delay_set(min_delay=1, max_delay=30)
        c.max_queued_messages_set(self.max_queued)
        c.max_inflight_messages_set(self.max_inflight)
        c.connect_async(self.host, self.port, self.keepalive)
        c.loop_start()

    def stop(self, flush_timeout_s=2.0):
        """Wait (bounded) for the last handed-over message, then disconnect."""
        info = self._last_info
        if info is not None and self.connected:
            try:
                info.wait_for_publish(flush_timeout_s)
            except (RuntimeError, ValueError):
                pass
        self.client.disconnect()
        self.client.loop_stop()
        self.connected = False

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        rc = getattr(reason_code, "value", reason_code)
        self.stats["last_connect_rc"] = rc
        self.connected = rc == 0
        if self.connected:
            self.stats["connects"] += 1

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.connected = False
        self.stats["disconnects"] += 1

    # ------------------------------------------------------------------ output
    def publish(self, topic, payload, *, qos=0, retain=False):
        if retain:
            raise ValueError("v1_events_are_never_retained")
        body = json.dumps(payload, separators=(",", ":"), allow_nan=False)
        if qos == 0 and not self.connected:
            self.stats["dropped_offline"] += 1
            return False
        try:
            info = self.client.publish(topic, body, qos, False)
        except (OSError, RuntimeError, ValueError):
            self.stats["dropped_error"] += 1
            return False
        rc = getattr(info, "rc", 0)
        if rc == MQTT_ERR_NO_CONN and qos > 0:
            self._last_info = info
            self.stats["queued_offline"] += 1  # paho delivers it after reconnect
            return True
        if rc != 0:
            self.stats["dropped_error"] += 1
            return False
        self._last_info = info
        self.stats["published"] += 1
        return True


def make_bus(profile, client_id="rover-gateway-v1", **kw):
    """Convenience: real paho client + profile dict from load_mqtt_profile()."""
    return MqttEventBus(paho_client(client_id), **profile, **kw)


__all__ = ["MqttEventBus", "MqttConfigError", "load_mqtt_profile", "paho_client", "make_bus",
           "DEFAULT_PROFILE_PATH"]
