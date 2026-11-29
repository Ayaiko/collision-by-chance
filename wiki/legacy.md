---
id: legacy
type: legacy
sources: [raw/2026-11-29-rover-architecture.md, raw/2026-11-29-sensor-spec.md, ../docs/legacy/mqtt-wifi-bench.md, ../gateway/README.md]
updated: 2026-11-29
---

# การตัดสินใจที่ถูกแทนที่ (legacy)

เก็บไว้เป็นประวัติ — ห้ามใช้เป็นแบบอ้างอิงงานใหม่ ผลทดสอบที่เคยได้ยังจริงอยู่ (ดู [history](history.md)) แต่ใช้กับแบบเดิม

| แบบเดิม | แหล่งเดิม | แทนที่ด้วย | เหตุ |
|---|---|---|---|
| ESP32 ต่อ Wi-Fi และ MQTT ตรงถึง Mosquitto บน Pi ผ่าน LAN (TCP 1883 ไม่มี TLS) | [docs/legacy/mqtt-wifi-bench.md](../docs/legacy/mqtt-wifi-bench.md), `tests/09_wifi_test`, `tests/10_mqtt_test` | USB Serial NDJSON; serial bridge บน Pi เป็นผู้ pub/sub MQTT แทน | [ADR-03](architecture/decisions.md) |
| Pi เป็นตัวกลางนอกรถ / ground gateway | starter เดิม `rover-backend-starter` | Pi ติดบนรถ | ADR-01 |
| Mosquitto ฟัง LAN IP + loopback | `gateway/install-broker.py` | bind loopback เว้นแต่ตั้งใจเปิด debug | ADR-07 |
| BMP280 บน ESP32, topic `rover/node/environment`, หน่วย Pa | `docs/wiring.md` เดิม, `tests/05`, สัญญาเดิม | BMP280 บน Pi, `rover/gateway/environment`, `pressure_hpa` | ADR-08 |
| KY-018 ย้ายไป Pi ผ่าน ADC ภายนอก, topic `rover/gateway/light` | `docs/wiring.md` เดิม, `gateway/README.md` เดิม | KY-018 อยู่ ESP32 ถาวร, `rover/node/light` | ADR-08 |
| `rover/ai/gesture` / สั่งรถด้วยท่ามือ (MediaPipe) | starter เดิม, `gateway/gesture/` | `rover/ai/detection` จำแนกสัญลักษณ์ | ขอบเขตใหม่ |
| สั่งด้วยเสียงไทยไปหาขวดแดง | `gateway/voice/` | เลือกภารกิจด้วยรีโมต IR | ขอบเขตใหม่ |
| `rover/gateway/ir` = คำสั่งเคลื่อนที่ Manual | starter เดิม, `gateway/README.md` | topic เดิม แต่ความหมายเป็นเลือกภารกิจ/START/STOP/RESET | ขอบเขตใหม่ |
| โหมด MANUAL ผ่านหน้าเว็บกดค้าง + `rover/preview/manual` | `gateway/README.md`, `roverctl.py intent` | mission state machine อัตโนมัติ (ไม่มี manual driving ในแบบ PoC) | ขอบเขตใหม่ |
| คำสั่ง `{id, action, issued_at, expires_at}` ใช้ Unix epoch + NTP | สัญญาเดิม, `10_mqtt_test` | `{session_id, command_id, action, speed_pct, ttl_ms}` หมดอายุด้วย monotonic clock ของ ESP32 | ADR-03/04 |
| Telemetry field `value`, `node`, `boot` | สัญญาเดิม, `roverctl.py` | field ตามชนิด (`distance_mm`, `detected` ...), `device_id`, `boot_id` | สัญญาใหม่ |
| FastAPI / InfluxDB / React | starter เดิม | ThingsBoard Cloud (เดิมใช้เป็น fallback ในเครื่องได้) | ADR-07 |
| SG90 servo 360° เป็นส่วนเสริม | [sensor-spec](raw/2026-11-29-sensor-spec.md) | เลื่อนออกไป (deferred) | ขอบเขตใหม่ |
| แบต 3,000–4,000 mAh | ค่าประมาณเดิม | ต้องคำนวณใหม่เมื่อมี Pi บนรถ | ADR-01 |
| โดรน, FlyVis, มอเตอร์/ใบพัดโดรนเดิม | แนวคิดก่อนหน้า | รถ 4 ล้อ | ขอบเขตใหม่ |

| ร่างสัญญา serial: frame ต่อเซนเซอร์ (`type:"distance"`), `command_id` เป็นตัวเลข, `FORWARD`+`speed_pct` ไม่มี arm แยก | `docs/serial-contract.md` (ร่าง 2026-11-29) | serial v1: `hello`/`telemetry`/`arm`/`drive`/`stop`/`status` ใน `shared/rover_v1/serial.schema.json` | interface kit v1 |
| ร่าง MQTT: namespace `rover/...`, gyro `_dps`, `rover/control/command` บน MQTT | `docs/mqtt-contract.md` (ร่าง 2026-11-29) | `rover/v1/...`, gyro `_rad_s`, ไม่มี command topic (mission → bridge in-process) | interface kit v1 |
| state machine มี SCAN/BACKTRACK | `docs/architecture.md §7` | v1: IDLE/READY/EXPLORE/VERIFY/FOUND/BLOCKED/FAULT/STOPPED; SCAN/BACKTRACK เลื่อนไปหลังทดสอบการหมุนจริง | rover-v1-interfaces §5 |

หมายเหตุ: ไม่มีไฟล์ของ `rover-backend-starter` (เช่น `backend/contract.py`) ในรีโปนี้ — ข้อมูลแถวที่อ้าง starter มาจาก [§9 ของเอกสารสถาปัตยกรรม](raw/2026-11-29-rover-architecture.md) เท่านั้น

## แผนนำทางแบบเขาวงกต (แทนที่ 2026-11-29)
สมมติฐานเดิม: เขาวงกต/ทางแยก, SCAN → BACKTRACK, DFS/Trémaux ที่ต้องมีป้าย ID ทางแยกหรือ encoder — ถูกแทนด้วย reactive search ในพื้นที่ไม่มีโครงสร้าง ([navigation](navigation.md), `../docs/navigation-v1.md`); `docs/architecture.md` §7 และ `docs/diagrams/mission-state-machine.*` เก็บไว้เป็นประวัติ
