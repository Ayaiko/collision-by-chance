# USB Serial contract: ESP32 ↔ Raspberry Pi

> **SUPERSEDED (2026-11-29) — ร่างก่อนหน้า ไม่ใช่สัญญาที่ใช้จริง.** สัญญาที่ใช้คือ v1: [rover-v1-interfaces.md](rover-v1-interfaces.md), [`shared/rover_v1/serial.schema.json`](../shared/rover_v1/serial.schema.json), [`shared/rover_v1/mqtt-topics.json`](../shared/rover_v1/mqtt-topics.json)
> ความต่างหลัก: frame แยกชนิด `hello`/`telemetry`/`status`/`arm`/`drive`/`stop` (ไม่ใช่ `type:"distance"` รายเซนเซอร์), `command_id` เป็น string, namespace `rover/v1/...`, gyro หน่วย **rad/s**, **ไม่มี** `rover/control/command` บน MQTT (mission → bridge แบบ in-process), ESP32 รับเฉพาะ FORWARD ≤ 25% ใน bench policy แรก


> **สถานะ: proposed** — ยังไม่มี firmware หรือ serial bridge ที่ใช้สัญญานี้ ตัวอย่างทั้งหมดเป็น schema ไม่ใช่ค่าที่วัดจริง
> ที่มา: [architecture.md §5.1](architecture.md) · แทนที่การต่อ Wi-Fi MQTT ตรงจาก ESP32 ([legacy](legacy/mqtt-wifi-bench.md))

## Physical / link

| รายการ | ค่า |
|---|---|
| สาย | USB จาก Pi ไป ESP32 (data + ไฟเลี้ยงเมื่อเหมาะสม) |
| พอร์ตฝั่ง Pi | `/dev/serial/by-id/...` ก่อน ไม่งั้น `/dev/ttyUSB*` / `/dev/ttyACM*` — ห้าม hardcode ตามชื่อบอร์ด |
| Baud / frame | `115200`, 8N1 (เริ่มต้น) |
| Framing | NDJSON — หนึ่ง JSON object ต่อบรรทัด จบด้วย `\n` |
| ไลบรารีฝั่ง Pi | `pyserial`; มีเพียง serial bridge ที่เปิดพอร์ต |
| Fallback | GPIO UART (ใช้เมื่อ USB มีปัญหาเท่านั้น) |

สิ่งที่ส่ง: telemetry, command, heartbeat, ACK/status — **ไม่ส่งภาพกล้อง**
MQTT ทำงานที่ application layer บน Pi ไม่ต้องห่อ MQTT ไว้ใน UART

## Envelope

| Field | ความหมาย |
|---|---|
| `v` | เวอร์ชันสัญญา (เริ่ม `1`) |
| `type` | `distance`, `motion`, `light`, `obstacle`, `heartbeat`, `command`, `control_status` |
| `device_id` | เช่น `rover01` |
| `boot_id` | สุ่มใหม่ทุกครั้งที่ ESP32 บูต |
| `seq` | เพิ่มทีละ 1 ต่อข้อความ |
| `uptime_ms` | เวลาตั้งแต่บูต (monotonic ของ ESP32) |
| `data` | payload ตามชนิด |

## ตัวอย่าง (schema เท่านั้น)

ESP32 → Pi telemetry
```json
{"v":1,"type":"distance","device_id":"rover01","boot_id":"example-boot","seq":101,"uptime_ms":12000,"data":{"distance_mm":350,"valid":true}}
```

Pi → ESP32 motion request
```json
{"v":1,"type":"command","session_id":"example-session","command_id":102,"action":"FORWARD","speed_pct":25,"ttl_ms":300}
```

ESP32 → Pi motor status
```json
{"v":1,"type":"control_status","device_id":"rover01","command_id":102,"actual_action":"STOP","safety_override":true,"reason":"OBSTACLE","seq":103,"uptime_ms":12100}
```

`speed_pct: 25` และ `ttl_ms: 300` เป็นค่าทดสอบเริ่มต้นที่เสนอเท่านั้น

## กติกาฝั่ง ESP32 (safety)

1. เริ่มแบบ **disarmed** — ต้องมี arm/mission handshake ก่อนรับคำสั่งเคลื่อนที่
2. ตรวจ `session_id` และ `command_id` ที่เพิ่มขึ้นเสมอ; ปฏิเสธซ้ำ/เก่า/ผิดรูปแบบ
3. จำกัด `speed_pct`; คำสั่งหมดอายุตาม `ttl_ms` ด้วย monotonic clock ของ ESP32 (ไม่ใช้เวลา epoch/NTP)
4. หยุดเองเมื่อ: obstacle ภายใน (VL53L0X/KY-032), serial เงียบ, ค่า safety ไม่ valid/เก่า, เอียงเกิน, controller fault — ตั้ง `safety_override:true` + `reason`
5. Reconnect/reset → ล้างคำสั่งทั้งหมดและต้อง re-arm
6. `actual_action` = สถานะที่ controller ใช้จริง ไม่ใช่ความเร็วล้อที่วัดได้ (ไม่มี encoder); ACK ไม่ใช่หลักฐานว่าล้อหมุน
7. หลีกเลี่ยงการถอย/หมุนอัตโนมัติในที่ที่ยังไม่ยืนยันระยะ

## กติกาฝั่ง Pi (serial bridge)

- รับมือ disconnect/reconnect, บอร์ดรีเซ็ต (`boot_id` เปลี่ยน), บรรทัดขาด/JSON เสีย (ทิ้งและนับ)
- แปลงเป็น MQTT ตาม [mqtt-contract](mqtt-contract.md) โดยเพิ่มเวลารับ UTC และเก็บ `uptime_ms` เดิม
- ส่ง STOP ก่อนคำสั่งอื่นเสมอ; refresh คำสั่งเคลื่อนที่ 5–10 Hz (ค่าเสนอ)
- ตั้งสิทธิ์ผู้ใช้ให้เข้าถึงพอร์ต (กลุ่ม `dialout`)
