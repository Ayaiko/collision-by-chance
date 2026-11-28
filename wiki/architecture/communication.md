---
id: communication
type: architecture
design: proposed
implementation: "ยังไม่มี serial bridge, ไม่มี firmware NDJSON, ไม่มี cloud sync — broker setup และ roverctl.py มีแต่เป็นของสัญญาเดิม (legacy)"
sources: [../raw/2026-11-29-rover-architecture.md, ../../docs/serial-contract.md, ../../docs/mqtt-contract.md]
updated: 2026-11-29
---

# การสื่อสาร: USB Serial → MQTT ในรถ → ThingsBoard

![MQTT data flow](../../docs/diagrams/mqtt-data-flow.png)

สัญญาฉบับเต็ม: [docs/serial-contract.md](../../docs/serial-contract.md) · [docs/mqtt-contract.md](../../docs/mqtt-contract.md)
สัญญาเดิม (ESP32 ต่อ Wi-Fi MQTT ตรง): [docs/legacy/mqtt-wifi-bench.md](../../docs/legacy/mqtt-wifi-bench.md)

## 1. ESP32 ↔ Pi: USB Serial — `proposed`

- 115200 baud, 8N1, **NDJSON** (หนึ่งบรรทัดต่อหนึ่ง JSON), USB-UART bridge หรือ native USB CDC ตามบอร์ดจริง
- Pi หาพอร์ตจาก `/dev/serial/by-id/` ก่อน ไม่งั้นดู `/dev/ttyUSB*`, `/dev/ttyACM*` — ห้าม hardcode ตามชื่อบอร์ด
- `pyserial`; มีเพียง serial bridge ที่เปิดพอร์ต; รับมือ disconnect/reconnect, บอร์ดรีเซ็ต, ข้อความขาด/เสีย
- ขนส่ง: telemetry, command, heartbeat, ACK/status — **ไม่ส่งภาพกล้อง**
- envelope: `v`, `type`, `device_id`, `boot_id`, `seq`, `uptime_ms`, `data`

กติกาความปลอดภัยของคำสั่ง: เริ่มแบบ disarmed ต้อง arm/mission handshake, ตรวจ `session_id` และ `command_id` ที่เพิ่มขึ้นเสมอ, ปฏิเสธซ้ำ/เก่า/ผิด, จำกัดความเร็ว, หมดอายุด้วย monotonic clock ของ ESP32 (`ttl_ms`), เมื่อ reconnect/reset ให้ล้างคำสั่งและ re-arm
`actual_action` คือสถานะที่ controller ใช้จริง ไม่ใช่ความเร็วล้อที่วัดได้ (ไม่มี encoder) — ACK ไม่ใช่หลักฐานว่ามอเตอร์หมุน

## 2. MQTT ในรถ (Mosquitto บน Pi) — `proposed`

serial bridge แปลงข้อความ ESP32 ↔ MQTT, บริการเซนเซอร์ Pi และ AI publish ตรง, mission manager publish คำสั่งให้ bridge ส่งต่อ
ใช้ auth/ACL ในเครื่อง, bind loopback เว้นแต่ตั้งใจเปิด debug บน LAN ที่เชื่อถือได้

| Topic | Publisher | Fields หลัก |
|---|---|---|
| `rover/node/distance` | ESP32 ผ่าน bridge | `distance_mm`, `valid` |
| `rover/node/motion` | ESP32 ผ่าน bridge | `accel_{x,y,z}_ms2`, `gyro_{x,y,z}_dps`, `roll_deg`, `pitch_deg`, `valid` |
| `rover/node/light` | ESP32 ผ่าน bridge | `light_raw`, `valid` |
| `rover/node/obstacle` | ESP32 ผ่าน bridge | `detected`, `valid` |
| `rover/gateway/environment` | Pi BMP280 | `temperature_c`, `pressure_hpa`, `valid` |
| `rover/gateway/ir` | Pi IR | `protocol`, `address`, `command`, `action`, `target_class` |
| `rover/ai/detection` | Pi inference | `target_class`, `detected_class`, `confidence`, `bbox`, `fps`, `inference_ms`, `frame_id`, `valid` |
| `rover/mission/status` | Mission manager | `mission_id`, `state`, `target_class`, `reason` |
| `rover/control/command` | Mission manager | `session_id`, `command_id`, `action`, `speed_pct`, `ttl_ms` |
| `rover/control/status` | ESP32 ผ่าน bridge | `command_id`, `actual_action`, `safety_override`, `reason` |
| `rover/device/heartbeat` | ESP32 ผ่าน bridge | `uptime_ms`, `boot_id` |

- metadata: `device_id`, `seq`, `simulated`, validity, timestamp; Pi เพิ่มเวลารับ UTC และเก็บ `uptime_ms` ของ ESP32
- ค่าที่ไม่มีใช้ `null` + `valid:false` — ห้ามปลอมค่า
- QoS 0 สำหรับข้อมูลถี่, QoS 1 สำหรับ event ที่จัดการซ้ำได้; คำสั่งเคลื่อนที่ **ห้าม retain**; STOP มี priority และมี watchdog ภายในเป็น fallback
- อัตราเสนอสำหรับ bench (ไม่ใช่ requirement ที่วัดแล้ว): ระยะ/proximity 10–20 Hz, IMU 10–20 Hz, แสง 2–5 Hz, BMP280 1 Hz, heartbeat 1 Hz, refresh คำสั่ง 5–10 Hz

## 3. ThingsBoard Cloud — `proposed`

- บริการ cloud sync บน Pi subscribe telemetry ที่เลือก แล้วส่งออก HTTPS Device API หรือ MQTT over TLS; token อยู่ใน secrets ในเครื่อง ห้ามเข้า Git
- device: `rover01` (ข้อมูล ESP32) และ `gateway01` (เซนเซอร์ Pi + AI + mission) — ตรวจสถานะบัญชีจริงก่อนสร้าง/ใช้ซ้ำ
- map topic ภายในไปที่ `v1/devices/me/telemetry` ด้วย credential แยกต่อ device; topic ภายใน**ไม่ใช่** endpoint ของ ThingsBoard
- downsample telemetry ปกติ (เริ่ม ~5 วินาที), ส่ง event ภารกิจ/alert ทันที, เก็บ timestamp ต้นฉบับ
- buffer SQLite/spool แบบจำกัดขนาดเมื่อออฟไลน์; sync แบบ async ไม่บล็อก AI/navigation/serial
- dashboard: ระยะ, obstacle, roll/pitch, แสง, อุณหภูมิ/ความกด, target/found class, confidence/FPS/latency, สถานะ controller และภารกิจ, กราฟย้อนหลัง; แยกข้อมูล stale และ simulated; **วิดีโอสดอยู่ในเครื่องเท่านั้น**

## สิ่งที่มีในรีโปตอนนี้
| ของ | สถานะ |
|---|---|
| `gateway/install-broker.py` (Mosquitto + บัญชีแยก Pi/ESP32, listener LAN) | `tested` (Pi จริง + client จำลอง) — แต่ ACL/topic เป็นของสัญญาเดิม ต้องปรับเป็น loopback + topic ใหม่ |
| `gateway/roverctl.py` (`ping`/`stop`/`auto-preview`) | `tested` (mock) — **legacy contract** |
| `tests/10_mqtt_test` | `tested` (compile) — **legacy** (ESP32 Wi-Fi MQTT) |
| serial bridge, NDJSON firmware, cloud sync | `proposed` |
