# Autonomous Symbol Search Rover — System Architecture

> **Document status:** Proposed PoC architecture (latest agreed design), not a record of completed integration tests.
> **Updated:** 29 November 2026 · Course: 2110575 IoT Systems and Digital Solutions, 2026/1
> **Scope:** Onboard Raspberry Pi + CSI camera, ESP32 sensor node, USB Serial, local MQTT, ThingsBoard Cloud.

## 1. Project overview

พัฒนารถหุ่นยนต์ขับเคลื่อนอัตโนมัติสี่ล้อสำหรับค้นหาเป้าหมายที่เลือก (สัญลักษณ์ 3 แบบหรือขวด) ใน **พื้นที่ในอาคารที่ไม่รู้จักและไม่มีโครงสร้าง** ซึ่งมีสิ่งกีดขวางวางสุ่ม (ไม่ใช่เขาวงกต — ไม่มีทางเดิน ทางแยก grid หรือ marker) โดยรถไม่ทราบตำแหน่งเป้าหมายล่วงหน้า ผู้ใช้เลือกภารกิจด้วยรีโมต IR รถสำรวจเส้นทาง หลีกเลี่ยงสิ่งกีดขวาง ใช้ AI จำแนกสัญลักษณ์ และหยุดเมื่อยืนยันว่าพบเป้าหมาย พร้อมบันทึกข้อมูลเซนเซอร์และผลภารกิจขึ้น IoT Cloud

**Core idea:** Classical navigation determines where the robot can go; lightweight AI determines whether what the robot sees matches its mission target.

### Fixed targets (PoC)

| Class ID (proposed) | Label | Target |
|---|---|---|
| 0 | `green_circle` | วงกลมสีเขียว |
| 1 | `red_triangle` | สามเหลี่ยมสีแดง |
| 2 | `blue_square` | สี่เหลี่ยมสีน้ำเงิน |
| 3 | `unknown` | ภาพอื่น / ไม่ใช่สัญลักษณ์ที่กำหนด |

Class IDs are a proposed contract and must match the actual trained model. `unknown` is a classifier class for representative negative samples; it is not a guarantee of detecting all out-of-distribution images. A low-confidence/invalid result must also be rejectable. Select one target per mission for the initial PoC. Multi-target missions are optional.

### In scope / out of scope

- **In:** 3 fixed targets, six sensor modules, camera, four motors, local automatic navigation, AI inference on Pi, MQTT, time-series telemetry, real-time/historical dashboard, evaluation.
- **Out (initial PoC):** drone, FlyVis, hand-gesture control, arbitrary image matching, LLM navigation, SLAM, reinforcement learning, remote cloud motor control, centimeter-accurate localization, and 3D mapping.
- **Deferred:** SG90 continuous-rotation servo, multi-target missions and alternative camera streaming architecture. No need to use the original drone motors or propellers.

## 2. Architectural decisions

| ID | Decision | Rationale / condition |
|---|---|---|
| ADR-01 | Raspberry Pi and ESP32 both mounted on rover | Avoid wireless video streaming; conditional on payload, motor torque and power tests. |
| ADR-02 | CSI camera connected directly to Pi | Existing camera; Pi captures images using Picamera2 where supported. No additional ESP32-CAM. |
| ADR-03 | USB Serial between ESP32 and Pi | Easier initial integration than direct GPIO UART; no IP configuration for this link. GPIO UART is fallback only. |
| ADR-04 | ESP32 owns physical motor control and local safety | Safety must not depend on AI, MQTT, or Internet. |
| ADR-05 | Pi owns perception, mission logic and navigation | Gateway also reads two physical sensors and hosts the local MQTT broker. |
| ADR-06 | Hybrid OpenCV + small CNN, inference on Pi | Candidate approach for resource-constrained PoC; train on laptop, benchmark on actual Pi. |
| ADR-07 | Mosquitto on Pi, ThingsBoard Cloud for monitoring | Decouple local control from cloud; no cloud RPC to actuate motors. |
| ADR-08 | Separate sensor allocation: 4 on ESP32, 2 on Pi | Reuse six available modules without adding a Pi ADC. Confirm course platform definitions. |
| ADR-09 | 4WD differential/skid-steer drive | Two motors per side; no steering servo required. Select suitable driver and GPIO mapping after checking hardware. |

## 3. System architecture

```mermaid
flowchart TB
    OP[Operator / IR remote]
    subgraph ROVER[Mobile rover — onboard]
        CAM[CSI camera]
        BMP[BMP280 — pressure and temperature]
        IR[KY-022 — IR receiver]
        subgraph PI[Raspberry Pi — Gateway and Edge AI]
            CAMAPP[Picamera2 + OpenCV]
            AI[Lightweight CNN inference service]
            GW[Gateway sensor service]
            NAV[Mission manager + navigation planner]
            MQTT[Local Mosquitto MQTT broker]
            BRIDGE[USB Serial bridge]
            SYNC[Cloud sync + local buffer]
            LOG[Local evaluation logs]
        end
        subgraph ESP[ESP32 — Sensor Node]
            READ[Sensor acquisition]
            SAFE[Local safety + command watchdog]
            MOTOR[Motor PWM and direction control]
        end
        S1[VL53L0X — distance]
        S2[MPU6050 — IMU]
        S3[KY-018 — light]
        S4[KY-032 — IR proximity]
        DRV[Motor drivers]
        WHEELS[4 TT gear motors]
        CAM -->|CSI| CAMAPP --> AI -->|detection events| MQTT
        BMP -->|I2C| GW
        IR -->|GPIO| GW --> MQTT
        S1 -->|I2C| READ
        S2 -->|I2C| READ
        S3 -->|ADC| READ
        S4 -->|GPIO| READ
        READ --> SAFE
        READ -->|USB Serial telemetry| BRIDGE
        BRIDGE -->|USB Serial command| SAFE
        SAFE --> MOTOR --> DRV --> WHEELS
        BRIDGE <-->|publish / subscribe| MQTT
        MQTT <-->|telemetry / motion requests| NAV
        MQTT --> SYNC
        MQTT --> LOG
    end
    OP -->|IR coded signal| IR
    SYNC -->|Outbound HTTPS or MQTT over TLS| TB[ThingsBoard Cloud]
    TB --> DB[Time-series storage]
    TB --> DASH[Live and historical dashboard]
```

> Pi and ESP32 are logically separate controllers even though both are physically mounted on the rover. USB Serial is the physical controller-to-controller transport. MQTT runs at the application layer on Pi; it is not necessary to encapsulate MQTT inside UART.

## 4. Hardware allocation and use cases

### 4.1 ESP32 — Sensor Node

| Device | Interface | Role | Demonstration |
|---|---|---|---|
| VL53L0X | I2C (`0x29` normally) | Front distance, wall/dead-end detection, safety distance | Approach a wall, stop before contact; scan alternative headings. |
| MPU6050 | I2C (`0x68` / `0x69`) | Acceleration, angular rate, estimated roll/pitch | Inclined or rough terrain; reduce speed or stop when limits are exceeded. |
| KY-018 | ADC | Relative light intensity | Dark tunnel; switch to cautious mode and flag poor visual conditions. |
| KY-032 | Digital GPIO | Near-field obstacle detection, redundant safety input | Insert a near-field obstacle; local stop without waiting for Pi. |
| ESP32-C3 SuperMini or ESP32 DevKit V1 | USB Serial | Read sensors, send telemetry, receive validated motion requests | Bench serial and sensor tests. |
| 4 × TT TGP gear motor (3–6 V stated model family) | Driver outputs | Drive four wheels | Forward, stop, turn left/right, controlled reverse where verified safe. |
| Dual H-bridge drivers (2 proposed) | GPIO / PWM | Independently drive four motor channels | Test direction/current with wheels lifted before floor testing. |

ESP32 DevKit V1 is preferred if more GPIO is required, but the final board has not been confirmed. Do not reuse SuperMini pin assignments blindly on DevKit. On classic ESP32, prefer an appropriate ADC1 pin for KY-018 if Wi-Fi is later enabled. KY-018 requires calibration and may need voltage scaling for the ADC range; do not label its raw value as lux. Confirm active-high/active-low behavior of KY-032.

### 4.2 Raspberry Pi — Gateway (onboard)

| Device | Interface | Role | Demonstration |
|---|---|---|---|
| BMP280 | I2C (`0x76` / `0x77`) | Ambient temperature and pressure at the rover | Monitor/log environmental conditions during exploration; compare readings across runs. |
| KY-022 | Digital GPIO / IR decoder | Receive coded IR remote input for mission selection, start, stop, reset | Press different remote keys and verify decoded mission events. |
| Raspberry Pi Camera | CSI ribbon cable | Capture front-facing image of target signs | Detect three printed targets and distractors under varied lighting and viewpoints. |
| Raspberry Pi | USB host, I2C, GPIO, CSI, Wi-Fi | Sensor gateway, AI, navigation, MQTT, cloud synchronization | Run local mission without Internet and sync monitoring data when online. |

Pi physical sensor connections (proposed): BMP280 SDA = BCM GPIO2 (physical pin 3), SCL = BCM GPIO3 (pin 5); KY-022 signal = BCM GPIO17 (pin 11) if unused and compatible with chosen decoder. Supply 3.3 V and GND for compatible modules only. Check actual breakout pin labels, voltage and Pi model before wiring. Camera uses a separate CSI port; connector and ribbon cable depend on the Pi generation. Power off before connecting CSI.

**Do not claim BMP280 can reliably localize a small ramp or infer a disaster hazard from pressure alone.** It is an environmental monitoring sensor. KY-022 receives mission commands, not distance measurements; physical stop/cutoff is separate.

### 4.3 Power architecture

```mermaid
flowchart LR
    MB[Motor battery + fuse + cutoff] --> MD[Motor drivers] --> M[TT motors x4]
    PB[Dedicated regulated 5 V supply] --> PI[Raspberry Pi]
    PI -->|CSI| CAM[Camera]
    PI -->|USB data + power where suitable| ESP[ESP32]
    PI --> GS[Gateway sensors]
    ESP --> NS[Node sensors]
    ESP -->|Logic control + compatible common GND| MD
```

- Motor supply must match actual motor/driver voltage and startup/stall current, not only average mAh. Select pack, regulator and fuse after measurements; the earlier 3,000–4,000 mAh estimate assumed no onboard Pi and is **not a total-system battery recommendation**.
- Pi supply must meet the actual model's 5 V power requirements, including camera and USB loads. A suitable separate power bank or regulator is the simplest initial approach. Check undervoltage under load and verify the rover can carry both power sources.
- Never feed the motor rail through Pi/ESP32 or breadboard power traces. Do not connect a 1S LiPo directly to a 3.3 V pin. Avoid conflicting USB and external board power sources. Reference logic grounds correctly when wired to motor drivers; separate high-current motor returns from signal wiring.
- Keep motor driver disabled by hardware default during boot/reset. Check stall current, driver temperature, cable routing, chassis balance and electrical noise. No motor test until wiring and cutoff are verified.

## 5. Communication architecture

### 5.1 ESP32 ↔ Pi: USB Serial

- Initial baud: `115200`, 8N1; newline-delimited JSON (NDJSON). USB-to-UART bridge or native USB CDC according to actual ESP32 board.
- Discover `/dev/serial/by-id/` where available, otherwise inspect `/dev/ttyUSB*` or `/dev/ttyACM*`; do not hardcode a port based on board name alone.
- Python `pyserial` on Pi. Only the serial bridge owns the port. Set access permissions and handle disconnect/reconnect, board reset and partial/malformed messages.
- USB Serial carries sensor telemetry, commands, heartbeat and ACK/status. It does not carry camera frames.
- Suggested message contract: versioned envelope with `type`, `device_id`, `boot_id`, `seq`, `uptime_ms`, `data`. Samples below are schema examples, not real readings.

**ESP32 → Pi: telemetry**

```json
{"v":1,"type":"distance","device_id":"rover01","boot_id":"example-boot","seq":101,"uptime_ms":12000,"data":{"distance_mm":350,"valid":true}}
```

**Pi → ESP32: motion request**

```json
{"v":1,"type":"command","session_id":"example-session","command_id":102,"action":"FORWARD","speed_pct":25,"ttl_ms":300}
```

**ESP32 → Pi: motor status**

```json
{"v":1,"type":"control_status","device_id":"rover01","command_id":102,"actual_action":"STOP","safety_override":true,"reason":"OBSTACLE","seq":103,"uptime_ms":12100}
```

`actual_action` is the applied controller state, not measured wheel speed unless encoders are added. The values `25` and `300` are initial proposed test settings only. Start disarmed; require explicit arm/mission handshake. Validate session and monotonic command IDs, reject duplicate/stale/invalid commands, bound speed, and expire accepted commands using ESP32's local monotonic clock. Do not treat a queue acknowledgement as proof of motor motion. On reconnect/reset, clear commands and require safe re-arming. Avoid autonomous reverse/turn in unverified clearance.

### 5.2 Local MQTT on Pi

Mosquitto is the local message broker. The serial bridge maps ESP32 messages to MQTT topics; Gateway sensors and AI publish directly. The mission manager publishes motion requests that the bridge forwards to ESP32. Use local authentication/ACL; bind to loopback unless trusted-LAN debugging is intentionally enabled.

| MQTT topic | Publisher (logical source) | Payload fields (examples) |
|---|---|---|
| `rover/node/distance` | ESP32 via serial bridge | `distance_mm`, `valid` |
| `rover/node/motion` | ESP32 via serial bridge | `accel_x_ms2`, `accel_y_ms2`, `accel_z_ms2`, `gyro_x_dps`, `gyro_y_dps`, `gyro_z_dps`, `roll_deg`, `pitch_deg`, `valid` |
| `rover/node/light` | ESP32 via serial bridge | `light_raw`, `valid` |
| `rover/node/obstacle` | ESP32 via serial bridge | `detected`, `valid` |
| `rover/gateway/environment` | Pi BMP280 service | `temperature_c`, `pressure_hpa`, `valid` |
| `rover/gateway/ir` | Pi IR service | `protocol`, `address`, `command`, `action`, `target_class` (when relevant) |
| `rover/ai/detection` | Pi inference service | `target_class`, `detected_class`, `confidence`, `bbox`, `fps`, `inference_ms`, `frame_id`, `valid` |
| `rover/mission/status` | Mission manager | `mission_id`, `state`, `target_class`, `reason` |
| `rover/control/command` | Mission manager | `session_id`, `command_id`, `action`, `speed_pct`, `ttl_ms` |
| `rover/control/status` | ESP32 via serial bridge | `command_id`, `actual_action`, `safety_override`, `reason` |
| `rover/device/heartbeat` | ESP32 via serial bridge | `uptime_ms`, `boot_id` |

Telemetry messages should include `device_id`, `seq` (where available), `simulated`, validity and timestamp metadata. Pi adds UTC receipt timestamps and preserves ESP32 uptime. Use `null`/validity for unavailable sensor values, never fake a distance. Select QoS 0 for high-rate noncritical data, QoS 1 where useful for events with duplicate handling. Motion requests **must not be retained**; avoid replay/queued motion on reconnection. Explicit STOP should have priority, with local watchdog as fallback.

Suggested bench rates (not measured requirements): distance/proximity 10–20 Hz telemetry or as supported, IMU 10–20 Hz telemetry (local acquisition may be faster), light 2–5 Hz, BMP280 1 Hz, heartbeat 1 Hz, motion command refresh 5–10 Hz, AI inference measured on Pi. Safety sensing and motor stop must be independent of telemetry publication rate.

### 5.3 ThingsBoard Cloud

- Pi cloud-sync service subscribes to selected local telemetry and sends it outbound via HTTPS Device API or MQTT over TLS using device credentials; keep device tokens in local secrets, never Git.
- Use existing device identities `rover01` (ESP32 data) and `gateway01` (Pi sensor + AI + mission data), creating/reusing them after checking actual account state.
- For ordinary ThingsBoard device MQTT API, map internal topics to `v1/devices/me/telemetry` using each device credential separately. Internal topic names are **not** ThingsBoard ingestion endpoints. Gateway API integration is optional, not necessary for two devices.
- Aggregate/downsample routine telemetry (e.g. every 5 seconds initially); upload mission/alert events promptly, store original measurement timestamps. Track account quota and local buffer growth; do not promise a specific free-tier quota without verification.
- Local bounded SQLite/spool or log buffer if Internet unavailable. Sync asynchronously; failures must not block AI/navigation or serial handling. Cloud dashboard must distinguish stale data and simulated data.
- Dashboard: current distance, obstacle, roll/pitch, light, temperature/pressure, target/found class, AI confidence/FPS/latency, controller state, mission status and historical graphs. Do not expose cloud credentials or add cloud motor RPC. Live video is local only by default.

## 6. AI design and evaluation

```mermaid
flowchart LR
    A[CSI camera frames] --> B[Picamera2 capture]
    B --> C[OpenCV ROI / color / contour extraction]
    C --> D[Crop and resize 64 x 64 RGB]
    D --> E[Lightweight CNN classifier]
    E --> F[Target match + confidence + multi-frame confirmation]
    F -->|valid detection| G[MQTT detection event]
    G --> H[Mission manager]
    H --> I[Stop / recheck / continue]
```

- **Image processing (criterion 7.1):** HSV/color masks, contours and ROI extraction with OpenCV. Keep candidates broad enough to include distractors; avoid hard-coding final class solely by color. Multiple ROIs may be processed per frame. Document that ROI misses are end-to-end failures.
- **AI (criterion 7.2 candidate):** small trained CNN with four classes and an explicit rejection path, served locally by a Pi inference process (MQTT interface; optional local HTTP API). Confirm whether the course requires an external AI service; if so add a nonblocking vision API verification step that does not drive motor control directly.
- **Proposed model:** input 64×64×3; Conv2D 16 → pool → Conv2D 32 → pool → Conv2D 64 → global average pooling → dense 32 → dense 4. About 25,796 trainable parameters for standard biased convolutions/dense layers with no added trainable normalization. FP32 weights ~103 KB; INT8 weights ~26 KB before runtime, activations, and file overhead. Export to TFLite/LiteRT, compare FP32 and INT8 if time permits. Runtime compatibility and FPS must be verified on the actual Pi model. YOLO Nano is a comparison/fallback, not a required second model.
- **Data:** begin with roughly 100 original images per target class and at least 50 negative examples as a planning target, with real camera angles, distance, different lighting and physical backgrounds. Include same-color wrong-shape and same-shape wrong-color distractors. Split original captures by scene/session before augmentation; test on unseen captures, not augmented copies of train frames.
- **Decision:** select the mission class via IR; CNN predicts candidate classes; accept only valid, sufficiently confident matching detections across multiple recent frames. Initial thresholds and confirmation window must be calibrated on validation data. Stop safely to verify a candidate; only then report success. Non-target/uncertain results must not end the mission. Camera/model failure during visual search should produce a safe hold/failure state.
- **Evaluation:** compare OpenCV-only baseline against hybrid CNN under the same held-out scenes. Record ROI recall, end-to-end target detection precision/recall/accuracy, false positives, confusion matrix, FPS and latency on Pi; optionally RAM/CPU/model size. Do not equate model confidence with measured accuracy. Report success and failure examples and actual mission completion rate.

## 7. Navigation and mission lifecycle

> **Updated 2026-11-29 (requirement correction):** the environment is an unknown, unstructured indoor area with randomly placed obstacles, not a maze. Navigation is **behaviour-based reactive search** — stop-and-scan, weighted direction selection, short-term action history with repetition penalties, bounded randomness, stuck recovery and multi-frame visual confirmation. DFS/Trémaux, junction graphs and SLAM are not used. Implementation and evidence: [navigation-v1.md](navigation-v1.md). The diagram below is the superseded maze-era proposal kept for history; the current one is `diagrams/navigation-state-machine.mmd`.

(Superseded) Use a deterministic state machine and classical navigation. A single front-facing ToF does not measure lateral clearance simultaneously; verify room for turns (now: turning disabled until commissioned). Do not assume IMU alone provides reliable global position.

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> READY: select target
    READY --> EXPLORE: start and safety checks pass
    EXPLORE --> SCAN: junction or obstacle
    SCAN --> EXPLORE: feasible heading found
    SCAN --> BACKTRACK: dead end with safe return
    BACKTRACK --> EXPLORE: return verified
    EXPLORE --> VERIFY: candidate target detected
    VERIFY --> EXPLORE: wrong or uncertain candidate
    VERIFY --> FOUND: confirmed target
    FOUND --> IDLE: reset
    EXPLORE --> SAFE_STOP: fault or stop request
    SCAN --> SAFE_STOP: unsafe clearance
    BACKTRACK --> SAFE_STOP: fault
    VERIFY --> SAFE_STOP: fault
    READY --> SAFE_STOP: fault
    SAFE_STOP --> IDLE: explicit reset
```

IR buttons are mapped after decoding actual protocol/address/command: 1 = green circle, 2 = red triangle, 3 = blue square, OK = START, designated key = STOP, optional RESET. Do not assume literal IR codes before reading the remote. Define precedence: local obstacle/watchdog/cutoff > operator STOP > mission state > navigation requests. Stop is latched until explicit safe reset/re-arm; no automatic restart after faults. On motor-controller fault, serial silence, invalid/stale safety readings, or unsafe tilt, stop locally. On cloud outage only, continue safely with local logic and buffer telemetry. Define timeout/no-target result when the bounded search is exhausted; do not loop indefinitely.

## 8. Repository layout (proposed Wiki/code organization)

```text
<project-repo>/
├── firmware/esp32/          # sensors, NDJSON, motor controller, safety
├── gateway/
│   ├── serial_bridge/       # serial ↔ MQTT translation
│   ├── sensors/             # BMP280, IR decoder
│   ├── camera/              # Picamera2 capture
│   ├── vision/              # OpenCV ROI and CNN inference service
│   ├── navigation/          # planner, mission state machine
│   ├── cloud_sync/          # ThingsBoard publisher, buffer
│   └── mosquitto/           # local broker and ACL
├── training/                # dataset, training, exports (laptop)
├── shared/                  # serial and MQTT schemas, class mapping
├── simulator/               # mock data, no real motor actuation
├── tests/                   # unit, bench, integration and evaluation
├── docs/                    # wiring, setup, architecture and results
└── README.md
```

## 9. Migration from earlier backend starter / Wiki

The previous `rover-backend-starter` archive used a ground gateway, ESP32 Wi-Fi MQTT, gesture AI and FastAPI/InfluxDB. Its `backend/contract.py` and README actually define those old topic/field names. The new architecture supersedes those assumptions. Reuse infrastructure patterns, not stale interfaces blindly.

| Previous | Current / action |
|---|---|
| `rover/node/environment` | `rover/gateway/environment` — BMP280 is on Pi |
| `rover/gateway/light` | `rover/node/light` — KY-018 is on ESP32 |
| `rover/ai/gesture` | `rover/ai/detection` — symbol inference, not hand gesture |
| `rover/gateway/ir` action = movement | Same topic but new mission selection/start/stop semantics; revise schema |
| Direct ESP32 MQTT | USB Serial bridge is actual MQTT publisher/subscriber on Pi |
| Mock-only control API | Preserve isolation; implement real local control only after safety tests |
| FastAPI / InfluxDB / React | Optional local development or course fallback; ThingsBoard is proposed monitoring stack |

Update contracts, ACLs, mock publishers, tests, diagrams and documentation consistently. Do not claim old Docker integration or hardware tests passed. Keep historical decisions under superseded/legacy labels where useful. Do not commit secrets, delete unrelated documents or overwrite verified results.

## 10. Course rubric coverage and evidence checklist

Based on the supplied one-page **2110575 Term Project Criteria 2026/1**. Full score is 25. These are planned evidence items, not earned scores.

| Criteria | Points | Evidence to produce |
|---|---:|---|
| 1–5: sensors + actuator | 5 | Six modules, diverse sensing modalities, I2C, ESP32 four sensors, Pi two sensors, four working motors; confirm course definitions and counting with instructor. |
| 6: camera/video | 1 | Actual CSI camera frames on Pi. |
| 7.1: image features/detection | 1 | OpenCV candidate ROI pipeline. |
| 7.2: AI service | 1 | Actual CNN inference service; confirm whether external service is mandatory. |
| 8: image affects behavior | 1 | Correct target causes stop/verification/mission completion; wrong target continues. |
| 9.1: quantitative | 1 | Measured FPS and accuracy; include latency and mission outcomes. |
| 9.2: qualitative | 1 | Successful and failed recognition/mission cases. |
| 10: MQTT | 3 | Live publish/subscribe demo with at least three distinct source topics and their purpose. |
| 11: server | 1 | Pi on-premise broker/processing service and cloud ingestion. |
| 12: time-series DB | 1 | ThingsBoard telemetry persistence and historical retrieval; confirm managed platform accepted. |
| 13: dashboard | 2 | Live and historical charts from actual measurements. |
| 14: presentation | 5 | Objectives + 2–3 SDGs, architecture, I/O, strengths/limitations, comparison with commercial inspection/education robots. |
| 15: video ~5 min | 2 | Demonstrate actual hardware, application and system operation; clear and concise recording. |
| **Total** | **25** | |

Slide/video deadline stated in supplied rubric: **2 December 2026, 09:00** via myCourseVille. Proposed SDGs: 9 (innovation), 11 (resilient communities), optionally 3 (health and well-being) if presenting a disaster-exploration use case. This is a research/education prototype, not a certified rescue robot.

### Minimum acceptance tests

| ID | Test | Expected outcome (verify, don't assume) |
|---|---|---|
| T01 | ESP32 four sensors + Pi two sensors | Read actual measurements/events, verify units and I2C addresses. |
| T02 | USB Serial bridge / malformed data | Telemetry received and invalid frames rejected; safe reconnect. |
| T03 | Front wall / sudden obstacle | Local stop before contact; log ToF/KY-032 event. |
| T04 | Dark tunnel / ramp | Light/IMU response and configured cautious behavior demonstrated. |
| T05 | BMP280 / IR remote | Live environmental data and distinct mission selection/stop codes. |
| T06 | Three targets + distractors | Correct mission selection, non-target rejection and verified target stop. |
| T07 | Camera or serial loss | Safe hold/stop; no stale command replay. |
| T08 | Cloud outage and reconnect | Local mission unaffected if onboard systems healthy; buffer and resume sync. |
| T09 | MQTT and cloud dashboard | Real data from 3+ source topics and time-series retrieval. |
| T10 | Power/payload | Four motors carry payload; no controller brownout, overheating or unsafe current under tested conditions. |

## 11. Implementation order and open decisions

1. Confirm exact Pi/ESP32/camera/driver models, motor current and power sources. Test CSI camera, serial port and I2C independently on bench.
2. Build ESP32 sensor acquisition and Pi gateway sensor services; implement serial bridge and MQTT contract with mock data first.
3. Train/export/evaluate small CNN and verify live CSI inference on Pi.
4. Test power and chassis, then implement motor driver and local failsafe with wheels lifted before slow floor tests.
5. Integrate mission manager, IR selection, target verification and bounded reactive search navigation in an unstructured area; exercise failure scenarios.
6. Connect ThingsBoard, capture real telemetry and evaluate, then prepare slides/video.

**Unresolved / must be verified:** Pi model/RAM/OS, camera model/ribbon compatibility, final ESP32 variant and pin map, motor-driver module and measured motor current, battery/regulator sizing and payload capacity, actual IR codes, course platform/AI service/database interpretation, localization strategy, actual inference speed, measured thresholds, cloud account setup. No real integration, training result, battery runtime, or motor safety pass is asserted in this document.
