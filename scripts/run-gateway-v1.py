#!/usr/bin/env python3
"""Run the rover v1 Pi gateway: serial bridge -> MQTT (local Mosquitto) -> ThingsBoard.

2-D navigation simulation (no broker, cloud or hardware):
  python3 scripts/run-gateway-v1.py --simulate
  python3 scripts/run-gateway-v1.py --simulate --sim-scenario comm_loss --sim-seed 100

Gateway integration simulation (simulated serial node and optional broker/cloud):
  python3 scripts/run-gateway-v1.py --simulate --sim-gateway --no-mqtt --no-cloud --seconds 10

On the Pi, read-only navigation and sensor logging:
  python3 scripts/run-gateway-v1.py --live-observe --target red_triangle --seconds 30

Live telemetry gateway (motion stays disabled):
  python3 scripts/run-gateway-v1.py --serial-port /dev/serial/by-id/<esp32>

MQTT profile: ~/.config/rover-gateway/mqtt-v1.json (from setup-mosquitto-v1.py).
ThingsBoard tokens: ~/.config/rover-gateway/thingsboard.json (setup-thingsboard.py).
The standard live telemetry gateway still needs its BMP280 and KY-022 adapters.
The read-only observer uses the CSI camera when a target is supplied.
"""
import argparse
import json
import math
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
    p.add_argument("--simulate", action="store_true", help="run the 2-D reactive navigation simulation")
    p.add_argument("--sim-gateway", action="store_true", help="simulate the gateway integration instead")
    p.add_argument("--reactive", action="store_true", help="use the reactive mission with --sim-gateway")
    p.add_argument("--sim-scenario", choices=runner.NAV_SIM_SCENARIOS, help="2-D arena preset (default: demo)")
    p.add_argument("--sim-seed", type=int, help="2-D seed (default: demo 3, other presets 100)")
    p.add_argument("--sim-target", choices=sorted(runner.NAV_SIM_TARGETS), help="target to select and start in simulation")
    p.add_argument("--allow-motion", action="store_true", help="exercise arm/drive with --sim-gateway")
    p.add_argument("--live-observe", action="store_true",
                   help="record physical inputs locally without writing to the node")
    p.add_argument("--target", choices=sorted(runner.SIM_SELECT),
                   help="enable CSI navigation preview for this symbol with --live-observe")
    p.add_argument("--serial-port", help="live: ESP32 port (default: discover /dev/serial/by-id)")
    p.add_argument("--mqtt-profile", type=Path)
    p.add_argument("--no-mqtt", action="store_true", help="no broker (simulate only)")
    p.add_argument("--tb-credentials", type=Path)
    p.add_argument("--no-cloud", action="store_true", help="do not send to ThingsBoard")
    p.add_argument("--seconds", type=float, default=0,
                   help="time budget (0: mission default in 2-D, 30 s for observation, "
                        "or until Ctrl+C in gateway)")
    p.add_argument("--period-ms", type=int, help="tick interval in ms (2-D: 100, gateway: 50)")
    a = p.parse_args()

    if not a.simulate and (a.sim_gateway or a.allow_motion or a.no_mqtt or a.sim_target):
        p.error("--sim-gateway/--allow-motion/--no-mqtt/--sim-target require --simulate")
    if a.period_ms is not None and a.period_ms < 1:
        p.error("--period-ms must be positive")
    if not math.isfinite(a.seconds * 1000) or a.seconds < 0:
        p.error("--seconds must be finite and non-negative")

    if a.simulate and a.serial_port:
        p.error("--serial-port is only valid in live mode")

    if a.target is not None and not a.live_observe:
        p.error("--target requires --live-observe")
    if a.live_observe:
        if any((a.simulate, a.reactive, a.sim_scenario is not None, a.sim_seed is not None,
                a.mqtt_profile, a.tb_credentials)):
            p.error("--live-observe reads physical inputs and outputs local JSON Lines")
        from gateway.rover_v1.live_navigation import run_observation
        return run_observation(serial_port=a.serial_port, target=a.target,
                               seconds=a.seconds or 30, period_ms=a.period_ms or 50)

    gateway_sim = any((a.sim_gateway, a.allow_motion, a.mqtt_profile, a.tb_credentials))
    if a.reactive and not (a.simulate and a.sim_gateway):
        p.error("--reactive requires --simulate --sim-gateway")
    if (a.sim_scenario is not None or a.sim_seed is not None) and (not a.simulate or gateway_sim):
        p.error("--sim-scenario/--sim-seed require 2-D navigation simulation")
    if a.simulate and not gateway_sim:
        stats = runner.run_navigation_simulation(
            target=a.sim_target, preset=a.sim_scenario or "demo", seed=a.sim_seed,
            dt_ms=a.period_ms or 100,
            max_ms=int(a.seconds * 1000) if a.seconds else None,
        )
        print(json.dumps(stats, indent=2))
        return 0

    if a.simulate and a.sim_target and a.sim_target not in runner.SIM_SELECT:
        p.error("the gateway integration simulation supports the three symbol targets")

    bus = sender = None
    try:
        profile = None if a.no_mqtt else load_mqtt_profile(a.mqtt_profile or DEFAULT_PROFILE_PATH)
        if not a.no_cloud:
            url, tokens = load_credentials(a.tb_credentials or DEFAULT_CREDENTIALS_PATH)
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
                          sim_target=a.sim_target, allow_motion=a.allow_motion, reactive=a.reactive)
    except (ServiceError, BridgeError, ImportError, OSError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        if bus is not None:
            bus.stop()
        return 1
    if gw.flusher:
        gw.flusher.start()
    try:
        gw.run(seconds=a.seconds or None, period_ms=a.period_ms or 50)
    except KeyboardInterrupt:
        pass
    finally:
        gw.close()
    stats = dict(gw.service.stats, simulated=a.simulate,
                 mission_state=gw.service.mission.state, mission_reason=gw.service.mission.reason,
                 mqtt=getattr(bus, "stats", None), cloud_pending=len(gw.service.cloud.pending()))
    print(json.dumps(stats, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
