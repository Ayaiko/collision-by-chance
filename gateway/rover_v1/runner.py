"""Run the simulated search or assemble the Pi gateway (CLI and E2E tests).

Execution paths:
- navigation simulation: standalone 2-D world and reactive mission;
- gateway simulation: SimulatedNodeTransport + scripted BMP280/IR + blank camera, all labelled
  simulated; `allow_motion` may be enabled to exercise the arm/drive path against
  the reference oracle (no hardware is touched);
- live: real serial port, real MQTT broker, optional ThingsBoard; any simulated
  component is refused and motion stays disabled (STOP only).

Real Pi drivers for BMP280 / KY-022 / Picamera2 and the OpenCV+CNN detector are
not implemented yet (pending hardware); in live mode they are reported missing
rather than replaced by mocks.
"""
from dataclasses import asdict
import math
import time
import uuid

from .cloud_sync import BackgroundFlusher, CloudSync
from .events import EventMapper, EventPublisher, FakeEventBus
from .interfaces import IRCode
from .mission import CommandOwner, ForwardNavigator, MissionController
from .navigation import TERMINAL, ReactiveNavigationMission
from .pi_adapters import (CameraMonitor, FakeCamera, FakeEnvironmentSensor, FakeIRReceiver,
                          IRMissionDecoder, load_keymap)
from .serial_bridge import SerialBridge
from .service import GatewayService, ServiceError
from .sim_world import FAULT_KINDS, SOLVABLE_KINDS, Box, Scenario, Thing, generate, run_episode

SIM_KEYMAP = {"protocol": "SIM", "address": 0, "keys": {
    "0x1": "select_green_circle", "0x2": "select_red_triangle", "0x3": "select_blue_square",
    "0x10": "start", "0x11": "stop", "0x12": "reset"}}
SIM_SELECT = {"green_circle": 0x1, "red_triangle": 0x2, "blue_square": 0x3}
NAV_SIM_TARGETS = (*SIM_SELECT, "bottle")


NAV_SIM_SCENARIOS = ("demo", *SOLVABLE_KINDS, *FAULT_KINDS)


def run_navigation_simulation(*, target=None, dt_ms=100, max_ms=None, preset="demo", seed=None):
    """Run a built-in scenario on a virtual clock and return its evidence."""
    if preset == "demo":
        target = target or "blue_square"
        kind = "bottle" if target == "bottle" else "sign"
        obstacle = Box(1010, 1200, 120, 400)
        goal = Thing(2360, 700, target, kind, None if kind == "bottle" else 1.4 * math.pi,
                     35 if kind == "bottle" else 25)
        scenario = Scenario(
            seed=3 if seed is None else seed, name="blocked-forward-demo",
            width=3000, height=2400, start=(500, 1200, 0.0), target=target,
            obstacles=[obstacle], things=[goal],
        )
    elif preset in NAV_SIM_SCENARIOS:
        scenario = generate(100 if seed is None else seed, preset, 3200, 2400, target=target)
        goal = next((thing for thing in scenario.things if thing.label == scenario.target), None)
    else:
        raise ValueError(f"unknown_simulation_preset:{preset}")

    transitions = []

    def record(time_ms, update, position, distance):
        transitions.append({
            "time_ms": time_ms, "state": update.state, "reason": update.reason,
            "position_mm": [round(x, 1) for x in position], "front_mm": distance.value,
            "action": update.intent.action,
        })

    result = run_episode(scenario, dt_ms=dt_ms, max_ms=max_ms, on_transition=record)
    arena = {
        "size_mm": [scenario.width, scenario.height], "start_mm": scenario.start[:2],
        "target_mm": [goal.x, goal.y] if goal is not None else None,
    }
    if preset == "demo":
        arena["obstacle"] = asdict(scenario.obstacles[0])
    else:
        arena["obstacles"] = [asdict(item) for item in scenario.obstacles]
    return {
        **asdict(result),
        "arena": arena,
        "transitions": transitions,
        "termination": "mission_terminal" if result.state in TERMINAL else "time_limit",
    }


def monotonic_ms():
    return time.monotonic_ns() // 1_000_000


def utc_ms():
    return time.time_ns() // 1_000_000


class Gateway:
    """Owns the service plus the threads/connections that must be closed."""

    def __init__(self, service, *, bus=None, flusher=None, transport=None):
        self.service, self.bus, self.flusher, self.transport = service, bus, flusher, transport

    def run(self, seconds=None, period_ms=50, sleep=time.sleep, clock=monotonic_ms):
        end = None if not seconds else clock() + int(seconds * 1000)
        while end is None or clock() < end:
            started = clock()
            self.service.tick()
            sleep(max(0.0, (period_ms - (clock() - started)) / 1000))

    def close(self):
        try:
            self.service.owner.apply("STOP", 0)  # leave the node stopped
            self.service.drain()                 # publish the node's final STOP status
        except Exception:
            pass
        if self.flusher:
            self.flusher.stop()
            self.service.cloud.flush()
        if self.bus is not None and hasattr(self.bus, "stop"):
            self.bus.stop()
        if self.transport is not None:
            self.transport.close()


def build(*, simulate, bus=None, cloud_sender=None, transport=None, sim_target=None,
          allow_motion=False, clock=monotonic_ms, utc=utc_ms, env_period_ms=5000,
          background_cloud=True, cloud_downsample_ms=5000, reactive=False):
    """Wire a GatewayService. `bus` None -> FakeEventBus (simulate only)."""
    if reactive and not simulate:
        raise ServiceError("reactive_gateway_requires_simulation")
    if not simulate and allow_motion:
        raise ServiceError("live_motion_requires_operator_authorized_bench_slice")
    if simulate:
        from .sim_node import SimulatedNodeTransport
        if transport is None:
            transport = SimulatedNodeTransport(clock)
        elif getattr(transport, "simulated", False) is not True:
            raise ServiceError("simulation_requires_simulated_serial_transport")
        env = FakeEnvironmentSensor([(24.0, 1008.0)] * 10**6, clock)
        codes = []
        if sim_target:
            codes = [IRCode("SIM", 0, SIM_SELECT[sim_target], False), IRCode("SIM", 0, 0x10, False)]
        ir, decoder = FakeIRReceiver(codes), IRMissionDecoder(load_keymap(SIM_KEYMAP))
        camera, monitor = FakeCamera(64, 48, clock), CameraMonitor(500, clock)
    else:
        if transport is None:
            raise ServiceError("live_mode_needs_a_serial_transport")
        env = ir = decoder = camera = monitor = None  # real drivers pending hardware
    bus = bus if bus is not None else FakeEventBus()
    bridge = SerialBridge(transport, clock)
    mapper = EventMapper(utc, lambda: uuid.uuid4().hex, simulated_link=simulate)
    cloud = CloudSync(cloud_sender or (lambda device, batch: None), clock,
                      downsample_ms=cloud_downsample_ms)
    mission = ReactiveNavigationMission(clock) if reactive else MissionController(ForwardNavigator(), clock)
    service = GatewayService(
        bridge=bridge, publisher=EventPublisher(bus), mapper=mapper, cloud=cloud,
        mission=mission, owner=CommandOwner(bridge),
        clock_ms=clock, env_sensor=env, ir_receiver=ir, ir_decoder=decoder, camera=camera,
        camera_monitor=monitor, live=not simulate, allow_motion=allow_motion,
        env_period_ms=env_period_ms, flush_cloud=not background_cloud)
    flusher = BackgroundFlusher(cloud, period_s=1.0) if background_cloud else None
    return Gateway(service, bus=bus, flusher=flusher, transport=transport)
