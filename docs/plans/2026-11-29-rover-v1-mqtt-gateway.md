# Plan: rover v1 MQTT adapter, broker config and Pi gateway service (slice 5 + 7 software)

Branch `feat/rover-v1-mqtt` (worktree), from `main` @ `303da84`. Contract: `docs/rover-v1-interfaces.md` §4, IF-14/IF-15, `shared/rover_v1/mqtt-topics.json`.

## Boundaries

| Boundary | Producer → consumer | Format / units | Error path | Acceptance tests |
|---|---|---|---|---|
| `MqttEventBus` (IF-14) | `EventPublisher` → Mosquitto | compact JSON (`allow_nan=False`), QoS 0 node/heartbeat, QoS 1 events, `retain=False` | never raises on network loss; QoS 0 dropped while offline, QoS 1 bounded by paho queue; counts drops | fake paho client: connect args, no subscribe, offline drop, queue bound, invalid payload rejected, non-loopback host refused unless explicit |
| Broker config v1 | `scripts/setup-mosquitto-v1.py` → Mosquitto | loopback-only listener, `allow_anonymous false`, password file, ACL generated from the topic contract | refuses to overwrite existing files; no command topic | ACL: gateway may write only contract topics, observer read-only, no `command`, legacy topics untouched |
| Cloud mapping | MQTT payload → `CloudSync` | per-device (`rover01`/`gateway01`) values; fields that collide on one device (`valid`, `reason`, `sample_ms`) prefixed with the topic leaf (`distance_valid`) — closes open question #23 | unknown topic rejected | collision-free on both devices, original names kept when unique, ts = `received_utc_ms` |
| `GatewayService.tick()` | bridge, IR, BMP280, camera/detector, mission → publisher, cloud, `CommandOwner` | Pi monotonic ms for freshness, UTC ms only for payload stamps | telemetry stale → mission FAULT; IR stop always stops; publish/cloud errors never stop the loop | fake transport/IR/env/camera: topics produced, IR select/start/stop, stale telemetry, link loss, no motion unless `allow_motion` |
| Live vs simulated | runner → service | live mode refuses any component with `simulated=True` | construction error | test |
| Simulated node | `SimulatedNodeTransport` (labelled simulated) | emits hello/telemetry, answers arm/drive/stop with status via `safety_reference.Gate` | malformed → status `malformed` | used by E2E only; never a live fallback |

Motion: the service sends only STOP unless `allow_motion=True`; the runner exposes `--allow-motion` only together with `--simulate` in this slice (live motion needs operator authorization and bench evidence).

## E2E (software integration)

Real Mosquitto (`mosquitto -c <temp conf>` on a random loopback port) + real paho clients + simulated node: every contract topic observed by a read-only subscriber; observer cannot publish; gateway cannot publish `rover/v1/control/command` or legacy topics. Skipped with "SKIPPED (not a pass)" when `mosquitto`/`paho` is missing; CI installs both.

## Out of scope (pending hardware)

Real BMP280/IR/Picamera2 drivers, OpenCV/CNN detector, durable on-disk spool, Pi systemd unit, hardware-in-loop.
