---
id: communication
type: architecture
design: proposed (v1 contract)
implementation: "codec Python/C++, serial bridge, event mapping, MQTT adapter, broker config, gateway service, cloud sync — tested (unit/mock) + software integration กับ Mosquitto จริงและ ESP32 จำลอง; ยังไม่เคยต่อพอร์ตจริงหรือรันบน Pi; ThingsBoard: provisioning + smoke telemetry (simulated) กับ thingsboard.cloud ผ่านแล้ว 2026-11-29 แต่ยังไม่มีข้อมูลเซนเซอร์จริง"
sources: [../../docs/rover-v1-interfaces.md, ../../shared/rover_v1/serial.schema.json, ../../shared/rover_v1/mqtt-topics.json, ../../docs/rover-v1-progress.md]
updated: 2026-11-29
---

# การสื่อสาร v1: USB Serial → MQTT ในรถ → ThingsBoard

![MQTT data flow](../../docs/diagrams/mqtt-data-flow.png)

แหล่งความจริง (machine-readable): [`serial.schema.json`](../../shared/rover_v1/serial.schema.json) · [`mqtt-topics.json`](../../shared/rover_v1/mqtt-topics.json) · [`classes.json`](../../shared/rover_v1/classes.json) · golden fixtures [`shared/rover_v1/fixtures/`](../../shared/rover_v1/fixtures)
เอกสาร: [rover-v1-interfaces.md §3–4](../../docs/rover-v1-interfaces.md) — ร่างก่อนหน้า (`docs/serial-contract.md`, `docs/mqtt-contract.md`) ถูกแทนที่แล้ว ([legacy](../legacy.md))

## 1. USB Serial v1 (ESP32 ↔ Pi)

- UTF-8 JSON + LF, ≤ 2048 ไบต์ก่อน LF, CRLF รับได้; 115200 8N1; ไม่มีข้อความ debug บนสาย
- Node ใช้ clock monotonic นับจากบูต (`uptime_ms`), `boot_id` เปลี่ยนทุกบูต, `seq` เพิ่มทุก frame; Pi ใช้ clock ของตัวเอง — **ห้ามเทียบ clock ข้ามบอร์ด**

| Frame | ผู้ส่ง | ความหมาย |
|---|---|---|
| `hello` | ESP32 | identity หลังบูต, `motor_enabled:false` เสมอ |
| `telemetry` | ESP32 | snapshot 4 sample (`distance` mm 0–4000, `motion` m/s² + **rad/s** + roll/pitch°, `light` 0–4095, `obstacle` bool) แต่ละตัวมี `valid`, `sample_ms`, `value` (null ถ้า invalid), `reason`; มี `simulated` |
| `arm` | Pi | เปิด session ใหม่ ผูกกับ `observed_seq` ล่าสุด — **ไม่ขยับมอเตอร์** |
| `drive` | Pi | `session_id`, `command_id`, `seq` เพิ่มขึ้น, `observed_seq`, `action`, `speed_pct` 1–100, `ttl_ms` 1–300 |
| `stop` | Pi | priority, ไม่ต้องมี lease, ยกเลิก session |
| `status` | ESP32 | ผลของคำสั่งที่อ้าง, `accepted`, `actual_action`, `motor_enabled`, `reason` — ยืนยันสถานะ logic เท่านั้น ไม่ใช่ความเร็วล้อ |

กติกา: arm ชัดแจ้ง (ไม่ re-arm อัตโนมัติ), รอ status accepted ก่อน drive, ไม่มีคิวคำสั่ง, duplicate seq ไม่ต่อ lease, TTL นับจากที่ node รับ, stop/reset/fault ยกเลิก session และต้องมี observation ใหม่ + start ใหม่

**สิ่งที่มีแล้ว (tested แบบ unit/native):**
- Python: `gateway/rover_v1/serial_contract.py` (kit), `serial_bridge.py` (drain แบบมีขอบเขต, reboot/seq, link timeout, gate arm→drive, FakeTransport, PySerialTransport, discover `/dev/serial/by-id`)
- C++17: `firmware/rover_v1/src/wire.cpp` encode node frames ตรง golden แบบ byte-exact, decode คำสั่งเข้มกว่า Python (ไม่รับ escape/non-ASCII); `safety.cpp` SafetyController
- ยังไม่ได้: พอร์ตจริง, Arduino build

## 2. MQTT ในรถ — namespace `rover/v1/...`

| Topic | Publisher | Fields (+ common: `device_id`, `event_id`, `received_utc_ms`, `simulated`) |
|---|---|---|
| `rover/v1/node/distance` | serial bridge | `distance_mm`, `valid`, `sample_ms`, `reason` (+ `boot_id`, `seq`, `uptime_ms`) |
| `rover/v1/node/motion` | serial bridge | `accel_{x,y,z}_ms2`, `gyro_{x,y,z}_rad_s`, `roll_deg`, `pitch_deg`, `valid`, `sample_ms`, `reason` |
| `rover/v1/node/light` | serial bridge | `light_raw`, `valid`, `sample_ms`, `reason` |
| `rover/v1/node/obstacle` | serial bridge | `detected`, `valid`, `sample_ms`, `reason` |
| `rover/v1/control/status` | serial bridge | `command_id`, `actual_action`, `motor_enabled`, `accepted`, `reason` |
| `rover/v1/device/heartbeat` | serial bridge | `connected`, `boot_id` |
| `rover/v1/gateway/environment` | BMP280 adapter | `temperature_c`, `pressure_hpa`, `valid` |
| `rover/v1/gateway/ir` | IR adapter | `protocol`, `address`, `command`, `repeat`, `event` |
| `rover/v1/ai/detection` | inference | `frame_id`, `label`, `confidence`, `bbox_xyxy`, `inference_ms`, `fps`, `valid` |
| `rover/v1/mission/status` | mission manager | `mission_id`, `state`, `target_class`, `reason` |

- **ไม่มี command topic** — mission manager เรียก serial bridge ใน process เดียวผ่าน `CommandOwner` ([navigation](../navigation.md))
- QoS 0 สำหรับ node/heartbeat, QoS 1 สำหรับ event, ไม่ retain (`EventPublisher`)
- topic เดิม `rover/node/...` ของ bench Wi-Fi ไม่ถูกแก้ ([legacy](../legacy.md))

**สิ่งที่มีแล้ว:** `events.py` (`EventMapper`, `EventPublisher`), `mqtt_adapter.py` (`MqttEventBus` paho, publish-only, loopback), `broker_config.py` + `scripts/setup-mosquitto-v1.py` (listener `127.0.0.1`, auth, ACL สร้างจาก contract: gateway เขียนได้เฉพาะ 10 topic, observer อ่านอย่างเดียว), `service.py`/`runner.py` (Pi loop) — tested (unit) + **E2E กับ Mosquitto 2.1.4 จริง + ESP32 จำลอง** ([gateway-v1](../../docs/gateway-v1.md)). **ยังไม่ได้:** รันบน Pi, ESP32 จริง

## 3. ThingsBoard Cloud — observation only

- device `rover01` (ข้อมูล ESP32) และ `gateway01` (Pi sensors + AI + mission) — **สร้างแล้วบน thingsboard.cloud** (2026-11-29, [ผลรัน](../../docs/thingsboard-setup.md))
- provisioning: `scripts/setup-thingsboard.py` (ผู้ใช้รันเอง, API key จาก env/prompt ไม่ถูกเก็บ) → device token ใน `~/.config/rover-gateway/thingsboard.json` (mode 600) — ดู [docs/thingsboard-setup.md](../../docs/thingsboard-setup.md)
- dashboard: `shared/rover_v1/thingsboard/rover-dashboard.json` (สร้างจาก `gateway/rover_v1/tb_dashboard.py`, เลือก device ด้วย type, ไม่มี widget ควบคุม) — สร้างบนบัญชีจริงแล้ว 2026-11-29 (ผู้ใช้ตรวจว่าแสดงผล); **เวอร์ชันใหม่เพิ่มคอลัมน์ validity — ต้องลบ dashboard เดิมใน UI แล้วรัน `--dashboard` ใหม่** ([วิธีใช้](../../docs/thingsboard-setup.md#4-dashboard))
- key ต่อ device จาก `cloud_map.py`: field ที่ชนกันใน device เดียวเติม prefix ตาม topic (`distance_valid`, `motion_reason`, `status_reason`, `environment_valid`, `detection_valid`); field ที่ไม่ชนใช้ชื่อเดิม; `simulated` ใช้ร่วม (สถานะของข้อมูลล่าสุด)
- ส่งข้อมูล: `CloudSync` (downsample ~5 s ต่อ topic, event ส่งทันที, dedupe, จำกัดจำนวน/ไบต์, backoff, enqueue ไม่ทำ I/O, ส่ง HTTP นอก lock ผ่าน `BackgroundFlusher` thread) → `ThingsBoardHttpSender` → `POST /api/v1/<device-token>/telemetry` พร้อม timestamp เดิม
- ไม่มี RPC / คำสั่งจาก cloud

**สถานะ:** device + dashboard อยู่บนบัญชีจริงแล้ว (smoke telemetry จำลองเท่านั้น); sender tested กับ HTTP จำลอง; buffer ยังอยู่ในหน่วยความจำ (durable spool pending)
