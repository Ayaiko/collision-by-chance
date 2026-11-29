#!/usr/bin/env python3
"""Run the rover v1 Pi gateway: serial bridge -> MQTT (local Mosquitto) -> ThingsBoard.

Simulation (no hardware; everything labelled simulated):
  python3 scripts/run-gateway-v1.py --simulate --no-mqtt --no-cloud --seconds 10
  python3 scripts/run-gateway-v1.py --simulate --sim-target green_circle --allow-motion

Live on the Pi (motion stays disabled: the gateway only ever sends STOP):
  python3 scripts/run-gateway-v1.py --serial-port /dev/serial/by-id/<esp32>

MQTT profile: ~/.config/rover-gateway/mqtt-v1.json (from setup-mosquitto-v1.py).
ThingsBoard tokens: ~/.config/rover-gateway/thingsboard.json (setup-thingsboard.py).
BMP280 / KY-022 / Picamera2 drivers and the vision detector are not wired yet
(pending hardware); live mode reports them missing instead of using mocks.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gateway.rover_v1 import runner  # noqa: E402
from gateway.rover_v1.mqtt_adapter import DEFAULT_PROFILE_PATH, load_mqtt_profile, make_bus  # noqa: E402
from gateway.rover_v1.serial_bridge import BridgeError  # noqa: E402
from gateway.rover_v1.service import ServiceError  # noqa: E402
from gateway.rover_v1.thingsboard import (DEFAULT_CREDENTIALS_PATH, ThingsBoardHttpSender,  # noqa: E402
                                          load_credentials)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--simulate", action="store_true", help="simulated node, sensors and camera")
    p.add_argument("--sim-target", choices=sorted(runner.SIM_SELECT), help="auto select + start (simulate)")
    p.add_argument("--allow-motion", action="store_true", help="exercise arm/drive (simulate only)")
    p.add_argument("--serial-port", help="live: ESP32 port (default: discover /dev/serial/by-id)")
    p.add_argument("--mqtt-profile", type=Path, default=DEFAULT_PROFILE_PATH)
    p.add_argument("--no-mqtt", action="store_true", help="no broker (simulate only)")
    p.add_argument("--tb-credentials", type=Path, default=DEFAULT_CREDENTIALS_PATH)
    p.add_argument("--no-cloud", action="store_true", help="do not send to ThingsBoard")
    p.add_argument("--seconds", type=float, default=0, help="run time (0 = until Ctrl+C)")
    p.add_argument("--period-ms", type=int, default=50)
    a = p.parse_args()

    if not a.simulate and (a.allow_motion or a.no_mqtt or a.sim_target):
        p.error("--allow-motion/--no-mqtt/--sim-target are only valid with --simulate")

    bus = sender = None
    try:
        profile = None if a.no_mqtt else load_mqtt_profile(a.mqtt_profile)
        if not a.no_cloud:
            url, tokens = load_credentials(a.tb_credentials)
            sender = ThingsBoardHttpSender(url, tokens)
        if profile:
            bus = make_bus(profile)
    except (OSError, ValueError, KeyError, ImportError) as exc:
        print(f"FAILED: configuration: {exc}", file=sys.stderr)
        return 1
    if bus is not None:
        bus.start()

    transport = None
    try:
        if not a.simulate:
            from gateway.rover_v1.serial_bridge import PySerialTransport, discover_port
            port = a.serial_port or discover_port()
            transport = PySerialTransport(port)
            print("live: BMP280, IR remote, camera and detector drivers are pending; not running",
                  file=sys.stderr)
        gw = runner.build(simulate=a.simulate, bus=bus, cloud_sender=sender, transport=transport,
                          sim_target=a.sim_target, allow_motion=a.allow_motion)
    except (ServiceError, BridgeError, ImportError, OSError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        if bus is not None:
            bus.stop()
        return 1
    if gw.flusher:
        gw.flusher.start()
    try:
        gw.run(seconds=a.seconds or None, period_ms=a.period_ms)
    except KeyboardInterrupt:
        pass
    finally:
        gw.close()
    stats = dict(gw.service.stats, mission_state=gw.service.mission.state,
                 mqtt=getattr(bus, "stats", None), cloud_pending=len(gw.service.cloud.pending()))
    print(json.dumps(stats, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
