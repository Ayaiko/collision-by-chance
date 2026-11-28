# MQTT contract (ในรถ, Mosquitto บน Raspberry Pi)

> **SUPERSEDED (2026-11-29) — ร่างก่อนหน้า ไม่ใช่สัญญาที่ใช้จริง.** สัญญาที่ใช้คือ v1: [rover-v1-interfaces.md](rover-v1-interfaces.md), [`shared/rover_v1/serial.schema.json`](../shared/rover_v1/serial.schema.json), [`shared/rover_v1/mqtt-topics.json`](../shared/rover_v1/mqtt-topics.json)
> ความต่างหลัก: frame แยกชนิด `hello`/`telemetry`/`status`/`arm`/`drive`/`stop` (ไม่ใช่ `type:"distance"` รายเซนเซอร์), `command_id` เป็น string, namespace `rover/v1/...`, gyro หน่วย **rad/s**, **ไม่มี** `rover/control/command` บน MQTT (mission → bridge แบบ in-process), ESP32 รับเฉพาะ FORWARD ≤ 25% ใน bench policy แรก


> **สถานะ: proposed** — ยังไม่มี serial bridge, บริการเซนเซอร์ Pi, inference service หรือ mission manager ที่ publish ตามสัญญานี้
> ที่มา: [architecture.md §5.2–5.3](architecture.md) · สัญญาเดิมที่ ESP32 ต่อ MQTT ตรง: [legacy/mqtt-wifi-bench.md](legacy/mqtt-wifi-bench.md)

ESP32 **ไม่ได้ต่อ broker เอง** — serial bridge บน Pi เป็นผู้ publish/subscribe แทน ([serial-contract](serial-contract.md))
บริการเซนเซอร์บน Pi และ AI publish ตรง; mission manager publish คำสั่งที่ bridge ส่งต่อให้ ESP32

## Broker
- Mosquitto บน Pi, ใช้ auth + ACL ในเครื่อง
- bind `127.0.0.1` เป็นค่าเริ่มต้น เปิด LAN เฉพาะเมื่อตั้งใจ debug บนเครือข่ายที่เชื่อถือได้
- ⚠️ `gateway/install-broker.py` ปัจจุบันตั้ง listener บน LAN IP และ ACL ตามสัญญาเดิม — ต้องปรับก่อนใช้กับสัญญานี้

## Topics

| Topic | Publisher | Fields หลัก | QoS / retain (เสนอ) |
|---|---|---|---|
| `rover/node/distance` | ESP32 ผ่าน bridge | `distance_mm`, `valid` | 0 / no |
| `rover/node/motion` | ESP32 ผ่าน bridge | `accel_x_ms2`, `accel_y_ms2`, `accel_z_ms2`, `gyro_x_dps`, `gyro_y_dps`, `gyro_z_dps`, `roll_deg`, `pitch_deg`, `valid` | 0 / no |
| `rover/node/light` | ESP32 ผ่าน bridge | `light_raw`, `valid` | 0 / no |
| `rover/node/obstacle` | ESP32 ผ่าน bridge | `detected`, `valid` | 0 / no |
| `rover/gateway/environment` | Pi BMP280 service | `temperature_c`, `pressure_hpa`, `valid` | 0 / no |
| `rover/gateway/ir` | Pi IR service | `protocol`, `address`, `command`, `action`, `target_class` | 1 / no |
| `rover/ai/detection` | Pi inference service | `target_class`, `detected_class`, `confidence`, `bbox`, `fps`, `inference_ms`, `frame_id`, `valid` | 1 / no |
| `rover/mission/status` | Mission manager | `mission_id`, `state`, `target_class`, `reason` | 1 / no |
| `rover/control/command` | Mission manager | `session_id`, `command_id`, `action`, `speed_pct`, `ttl_ms` | 1 / **ห้าม retain** |
| `rover/control/status` | ESP32 ผ่าน bridge | `command_id`, `actual_action`, `safety_override`, `reason` | 1 / no |
| `rover/device/heartbeat` | ESP32 ผ่าน bridge | `uptime_ms`, `boot_id` | 0 / no |

คอลัมน์ QoS เป็นข้อเสนอตามหลัก "QoS 0 สำหรับข้อมูลถี่, QoS 1 สำหรับ event ที่จัดการซ้ำได้" ยังไม่ได้ตกลงรายข้อ

## กติกา
- ทุก telemetry มี `device_id`, `seq` (ถ้ามี), `simulated`, validity และ timestamp; Pi เพิ่มเวลารับ UTC และเก็บ `uptime_ms` ของ ESP32
- ค่าที่ไม่มี: `null` + `valid:false` — ห้ามปลอมระยะหรือค่าอื่น
- คำสั่งเคลื่อนที่ไม่ retain และห้าม replay/queue เมื่อ reconnect; STOP มี priority; watchdog ภายใน ESP32 เป็น fallback
- อัตราเสนอสำหรับ bench (ไม่ใช่ค่าที่วัดแล้ว): distance/proximity 10–20 Hz, IMU 10–20 Hz, light 2–5 Hz, BMP280 1 Hz, heartbeat 1 Hz, command refresh 5–10 Hz
- safety sensing และการหยุดมอเตอร์ต้องไม่ขึ้นกับอัตรา publish

## ThingsBoard Cloud (outbound จาก Pi)
- บริการ cloud sync subscribe topic ที่เลือก แล้วส่ง HTTPS Device API หรือ MQTT over TLS
- device `rover01` = ข้อมูลจาก ESP32, `gateway01` = เซนเซอร์ Pi + AI + mission (ตรวจบัญชีจริงก่อนสร้าง)
- ส่งไปที่ `v1/devices/me/telemetry` ด้วย credential แยกต่อ device — topic ภายในข้างบน**ไม่ใช่** endpoint ของ ThingsBoard
- downsample telemetry ปกติ (~5 s เริ่มต้น), ส่ง event ทันที, เก็บ timestamp ต้นฉบับ, buffer แบบจำกัดเมื่อออฟไลน์
- **ไม่มี cloud RPC สั่งมอเตอร์**; token อยู่ใน secrets ในเครื่อง ไม่เข้า Git

## Migration จากสัญญาเดิม
| เดิม | ใหม่ |
|---|---|
| ESP32 publish ตรง (`10_mqtt_test`) | serial bridge publish แทน |
| `rover/node/environment` | `rover/gateway/environment` |
| (แบบเดิมบางฉบับ) `rover/gateway/light` | `rover/node/light` |
| `rover/ai/gesture` | `rover/ai/detection` |
| field `value`, `node`, `boot` | field ตามชนิด, `device_id`, `boot_id` |
| คำสั่ง `id`, `issued_at`, `expires_at` (epoch + NTP) | `session_id`, `command_id`, `ttl_ms` (monotonic ESP32) |
| `rover/preview/manual` (`roverctl.py intent`) | ไม่มีในแบบใหม่ |
