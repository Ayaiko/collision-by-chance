# Collision by Chance — contract-first v1 (proposed)

**Baseline inspected:** `Ayaiko/collision-by-chance`, `main`, commit `81a3e339d8f119cd898316c552976c410ad4d6b7`.
**Status:** design and executable Python contract kit; not production firmware, trained model, hardware integration or cloud provisioning. Existing MQTT bench, gesture/voice demos and simulator remain legacy and must keep passing their regression tests.

## 1. Product and architecture

One onboard rover searches a user-selected target (printed green circle, red triangle, blue square, or a bottle) in an unknown, unstructured, bounded, flat indoor area with randomly placed obstacles — not a maze (amended 2026-11-29; no corridors, junctions, grid, predefined paths, markers or absolute localisation). Pi connects directly to CSI camera; Pi runs OpenCV + lightweight CNN, mission manager, classical planner, serial bridge, local MQTT and outbound ThingsBoard synchronization. ESP32 owns sensor sampling and all physical motor control/safety. Both controllers are on the rover, conditional on payload, motor torque and stable power. USB Serial is preferred; GPIO UART can be an alternative adapter after hardware confirmation. No Wi-Fi required between boards. No cloud motor control. Pi must not depend on cloud for local decisions.

```mermaid
flowchart TD
  TOF[VL53L0X] --> ESP[ESP32 node]
  IMU[MPU6050] --> ESP
  LDR[KY-018] --> ESP
  IR[KY-032] --> ESP
  ESP --> GATE[Local watchdog and safety]
  GATE --> DRIVER[Motor drivers / TT motor x4]
  ESP <-->|USB Serial NDJSON v1| BRIDGE[Pi serial bridge]
  CAM[CSI camera] --> CAP[Picamera2 camera adapter]
  CAP --> CV[OpenCV candidate extraction]
  CV --> CNN[Lightweight CNN]
  BMP[BMP280] --> ENV[Pi environment adapter]
  REM[KY-022 / IR remote] --> RX[Pi IR decoder]
  RX --> MISSION[Mission manager]
  CNN --> MISSION
  BRIDGE --> MISSION
  MISSION <--> NAV[Classical navigation]
  MISSION -->|Single command owner| BRIDGE
  BRIDGE --> MQTT[Local Mosquitto]
  ENV --> MQTT
  RX --> MQTT
  CNN --> MQTT
  MISSION --> MQTT
  MQTT --> SYNC[Bounded async cloud sync]
  SYNC --> TB[ThingsBoard monitoring and history]
```

## 2. Physical and logical interfaces

The Python ports are in `gateway/rover_v1/interfaces.py`. C++17 node ports are in `firmware/rover_v1/include/ports.hpp`; implement concrete adapters and the matching wire codec for the actual MCU. Python ports are not code running on the MCU. Separate `init/read/health` and calibration from business rules. Each sample records validity, value, monotonic sample time and reason; unavailable/invalid values are null, never fabricated zero. Hardware failure should result in explicit invalid data or a typed error. No blocking AI or cloud calls on safety loop.

| ID | Module / owner | Input → output / unit | Mock or acceptance test |
|---|---|---|---|
| IF-01 | VL53L0X / ESP32 I2C | range status → `Sample[int]` mm | clear, wall, out-of-range, unplug, stale |
| IF-02 | MPU6050 / ESP32 I2C | accel m/s², gyro rad/s, estimated roll/pitch degrees | stable, incline, disconnected, angle unavailable |
| IF-03 | KY-018 / ESP32 ADC | raw 12-bit 0..4095, calibrated polarity; not lux | light/dark, saturation, invalid |
| IF-04 | KY-032 / ESP32 GPIO | calibrated active polarity → bool `True=blocked` | clear, near obstacle, stuck/invalid |
| IF-05 | Motor driver / ESP32 | validated action and PWM percent → applied logical state; not measured speed | boot disabled, watchdog, direction mapping, lifted-wheel test pending |
| IF-06 | Serial bridge / Pi | bounded UTF-8 NDJSON ↔ validated frames | chunking, malformed, duplicate, reboot, disconnect |
| IF-07 | BMP280 / Pi I2C | temperature °C, pressure hPa | normal, changed ambient, invalid; convert Pa to hPa once if driver uses Pa |
| IF-08 | KY-022 / Pi GPIO | decoded protocol/address/command/repeat → mission select/start/stop | known keys, unknown/repeat, decoder failure; never guess actual key codes |
| IF-09 | Picamera2 / Pi CSI | `Frame` RGB888, frame_id, capture time | file/replay/fake clock, missing/stale camera |
| IF-10 | OpenCV / Pi | Frame → candidate ROI, xyxy pixel box, RGB 64×64×3 | target, negatives, missed ROI, out-of-frame boxes |
| IF-11 | CNN / Pi | candidate → label, confidence 0..1, latency ms, validity | class order, shape/color confusers, threshold, invalid model |
| IF-12 | Navigator / Pi | observation + gyro-measured scan readings → navigation decision + motion intent | blocked forward, alternative heading, unsafe turn rejected, repetition, stuck, no admissible heading, unknown (`out_of_range`) clearance |
| IF-13 | Mission manager / Pi | target, sensor and visual observations → state + intent | non-target, recheck, found, stale camera, stop/fault |
| IF-14 | Mosquitto / Pi | local event messages → subscribers | QoS/reconnect, duplicate events, topic ACL, no command replay |
| IF-15 | Cloud sync / Pi | event → bounded durable queue → ThingsBoard | unavailable network, retry, backpressure, duplicate IDs |

GPIO pins, polarity, camera driver support, wheelbase, motor driver, power/stop thresholds are config pending actual boards. Prior `docs/wiring.md` is a bench guide, not the final allocation. BMP280 now on moving Pi, so measures ambient on rover. Sensor counts: 4 on ESP32, 2 on Pi, 1 CSI camera. Validate course platform/AI service definitions with instructor.

## 3. Serial v1

Single source of wire shape: `shared/rover_v1/serial.schema.json`. The Python codec adds semantic checks (integer tokens, finite values, sample time, consistency). Frames: UTF-8 JSON + LF, optional CRLF accepted, at most 2048 bytes before LF. Initially USB 115200 8N1. No human debug text on wire. Only one serial owner; use `/dev/serial/by-id` where available, else discover device; do not hardcode. Clear parser and pending output on link reset. Do not block local motor safety on I/O. Reject bad frames; if link/decoder fault while armed, stop. Node uses a monotonic boot-relative counter extended across millis rollover, not UTC. `boot_id` changes after reboot; node `seq` increases across frames. Command seq separate per session; counters are integral and limited by the schema. Pi uses its own monotonic receipt clock; never compare absolute monotonic clocks across devices.

### Frame types

| Type | Producer | Required semantics |
|---|---|---|
| `hello` | ESP32 | boot identity, current seq, uptime, motor disabled |
| `telemetry` | ESP32 | one snapshot of 4 independently timestamped samples; valid and null semantics |
| `arm` | Pi | fresh operator/mission start, current boot, unique session, recent observed telemetry seq; no motion |
| `drive` | Pi | boot/session/command ID, strictly increasing seq, observed recent telemetry seq, action/speed/TTL |
| `stop` | Pi | priority request; accepted without lease; invalidate session and stop before further motion |
| `status` | ESP32 | correlated command ID, accepted/rejected, actual applied logical action, reason and motor state |

Example commands (illustrative, not sent to any motor):

```json
{"v":1,"type":"arm","boot_id":"boot1","session_id":"session1","command_id":"c1","seq":1,"observed_seq":101}
{"v":1,"type":"drive","boot_id":"boot1","session_id":"session1","command_id":"c2","seq":2,"observed_seq":102,"action":"FORWARD","speed_pct":20,"ttl_ms":300}
{"v":1,"type":"stop","command_id":"stop1"}
```

**Protocol rules:** explicit arm (do not replay or automatically rearm), wait for matching accepted status before sending drive, never buffer a queue of motion, bind each motion request to a recent node-emitted telemetry sequence; verify its age on node's clock and independently check newest sensor readings. Duplicate seq never refreshes lease. TTL is measured from acceptance on node, bounded by 300 ms; old serial-buffered commands cannot become fresh solely because they were received now. Stop/reset/fault revokes session and requires newer observation and explicit new mission start. Device sends state even if rejected. Status proves applied control logic only. A rejected duplicate can report a prior still-active command; accepted refers to the correlated request, not the applied state. `safety_reference.py` is a pure test oracle with conservative forward-only policy, not the firmware; production needs bounded session storage, transport-fault integration, local sensor validity and hardware enable controls. 350 mm, 300 ms, 15° and 25% are uncalibrated bench examples. For turn/reverse, assess clearance and physical stopping distance before enabling. In live mode reject simulated data and use physical cutoff, no auto fallback.

## 4. MQTT and Cloud

Use new namespace `rover/v1/...` as listed in `shared/rover_v1/mqtt-topics.json`. This is a proposed topic/field map, not yet an implemented adapter or full MQTT schema. Do not overwrite existing `rover/node/...` Wi-Fi bench contracts. Pi serial bridge publishes node readings and status; BMP280 and IR services publish gateway events; inference and mission manager publish their own results. For first implementation the mission manager calls a single local serial bridge interface (in-process), **not MQTT motor command topics**. MQTT remains the event bus for distinct data sources and dashboard, satisfying the intended at-least-three-source topics design. This avoids simultaneous controllers and queued movement on reconnect. No Cloud RPC. If the team later needs MQTT commands, version the contract and require dedicated authorization, leases, replay protection and tests before enabling.

Pi adds UTC receipt time, event_id, device_id, simulated flag, preserves node boot/seq/sample uptime. Node telemetry invalid values remain null and not plotted as real measurement. Use loopback authenticated broker by default. Cloud sync batches/downsamples routine values (start 5 s if quota allows), retains event timestamps and sends via HTTPS/TLS to `rover01` and `gateway01` after checking actual device credentials. Store retry queue bounded by count and bytes; do not block serial or AI. Dashboard shows last update, source, sensor validity, mission/AI state; historical graphs. Keep all credentials in local secrets. Confirm actual cloud limits and whether managed storage is accepted by course.

## 5. AI and navigation

Classes fixed in `shared/rover_v1/classes.json` (0 green circle, 1 red triangle, 2 blue square, 3 unknown). Train on laptop; deploy lightweight CNN/TFLite to Pi after checking model/OS support. OpenCV ROI uses color and contours only for candidate extraction, not final ground truth. Model normalization and quantization parameters must come from exported metadata; don't invent them. Negative/distractor examples include wrong-color same shape, same-color wrong shape, no sign, low light, blur and occlusion. Split by capture/session before augmentation. Compare OpenCV-only baseline to CNN end-to-end; record ROI misses, class precision/recall, accuracy, FPS and latency on Pi (no fabricated benchmarks). Classifier confidence is not accuracy. Distinct frames within a bounded age window must confirm target; stop before verifying. Low confidence/unknown never ends a mission. Camera failure means safe hold/fault. Local inference service proposed; instructor may require separate external AI service.

**Amended 2026-11-29 (v1b, [navigation-v1.md](navigation-v1.md)):** the reactive search mission `ReactiveNavigationMission` uses explicit states `IDLE, ARMING, EXPLORING, SCANNING, SELECTING_DIRECTION, TURNING, MOVING, OBSTACLE_STOP, RECOVERY, TARGET_VERIFY, MISSION_COMPLETE, SEARCH_TIMEOUT, INCOMPLETE, FAULT, EMERGENCY_STOP` (never NOT_FOUND); targets are listed in `shared/rover_v1/targets.json` (symbols via OpenCV/CNN, `bottle` via a pretrained detector whose label index comes from its own label file). Turning stays disabled unless a commissioning record exists; the serial gate and `CommandOwner` remain forward-only; no serial/MQTT wire change. The original forward-only bench mission below is kept: deterministic mission states `IDLE → READY → EXPLORE → VERIFY → FOUND`; non-target resumes EXPLORE, unsafe/stale/no link enters STOPPED/FAULT, blocked/unknown path enters BLOCKED. Start with simple course and forward bench; add stop-turn-scan only after physical clearance and turn tests. DFS/Trémaux requires reliable junction identity, heading and transitions. IMU alone does not locate the rover; choose visible markers or verified encoder strategy before claiming general maze solving. Navigation and AI must never issue raw PWM directly. Pi model version, GPIO and battery sizing are still open hardware decisions.

## 6. Work packages (order and acceptance)

| Slice | Deliverable | Gate |
|---|---|---|
| 0 | Preserve baseline; install pinned skills; agree v1 | current branch, legacy regressions, contract tests, review |
| 1 | C++ serial encode/decode and real sensor HAL, Python bridge | same golden fixtures in both languages, malformed/reboot tests, compile actual board, no GPIO motion |
| 2 | Pi BMP280/IR/camera adapters and mock equivalents | fixture and fault tests, real Pi smoke tests separately |
| 3 | Dataset, classifier, OpenCV ROI, model manifest | held-out data test, correct class order, Pi runtime benchmark pending |
| 4 | Mission state machine, navigator, simulated scene integration | same target/decoy scenarios, stop/fault/camera stale/no path tests, no direct motor access |
| 5 | MQTT mapping and cloud sync | distinct topics, replay/queue limit/reconnect and historical data tests, no cloud motor command |
| 6 | Firmware local safety and calibrated motor driver | independent watchdog, safe boot, current/power checks, motor tests wheels lifted only with operator authorization |
| 7 | Integration and evaluation | simulator E2E, approved real test, accuracy/FPS, success/failure case evidence, course rubric |

Every slice uses RED→GREEN→refactor; regression failure blocks merge. New CI executes Python contracts and existing simulator/gesture/voice suites separately and compiles/runs the native C++ port smoke test. The latter is not an Arduino cross-compile. Cross-compile and full-system hardware tests need their own gates after real environment is known. Skills do not guarantee bug-free behavior; tests must exercise actual contracts and fault modes.
