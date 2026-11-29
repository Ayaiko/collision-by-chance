---
id: roadmap
type: roadmap
sources: [raw/2026-11-29-rover-architecture.md]
updated: 2026-11-29
---

# Development roadmap

## Work packages ของสัญญา v1 ([rover-v1-interfaces.md §6](../docs/rover-v1-interfaces.md))

| Slice | งาน | สถานะ (2026-11-29) | ที่ยังค้าง |
|---|---|---|---|
| 0 | baseline, overlay kit, pinned skills | **done** — tested (unit) | — (CI บน GitHub ผ่านแล้ว 2026-11-29) |
| 1 | serial codec C++/Python + bridge + HAL | **ส่วน software done** — tested (unit + native C++) | Arduino HAL, compile บอร์ดจริง, พอร์ตจริง |
| 2 | Pi BMP280/IR/camera adapters + mocks | **ส่วน software done** — tested (unit) | driver จริง, Picamera2, smoke test บน Pi |
| 3 | dataset, classifier, OpenCV ROI, manifest | **manifest เท่านั้น** — tested (unit) | ทั้งหมดที่เหลือ (ไม่มีภาพ/OpenCV/TFLite) |
| 4 | mission, navigator, simulated scenes | **forward-only bench done + reactive search v1b (software)** — stop-and-scan, weighted scoring, recovery, 2-D arena, benchmark 36 seeds — tested (unit + sim + service integration) | commissioning การหมุนบนรถจริง, OpenCV/โมเดลขวดจริง, ทดสอบวิ่งจริง |
| 5 | MQTT mapping + cloud sync | **software done** — paho adapter, broker conf + ACL, cloud key mapping (#23), background upload — tested (unit + E2E Mosquitto จริง/ESP32 จำลอง); ThingsBoard device + dashboard อยู่บนบัญชีจริง | รันบน Pi, ส่งข้อมูลจริงจาก ESP32, durable spool, re-import dashboard ที่มีคอลัมน์ validity |
| 6 | firmware safety + motor driver | **SafetyController portable done** — tested (native C++) | MotorDriver จริง, GPIO, Arduino loop, ทดสอบยกล้อ (ต้องได้รับอนุญาต) |
| 7 | integration + evaluation | **software loop บางส่วน** — `GatewayService` + runner `--simulate` (E2E ผ่าน broker จริง) | driver Pi จริง, detector, รันบน Pi, ESP32 จริง, ประเมินผล |

## แผนเดิมตามเอกสารสถาปัตยกรรม

กำหนดส่ง slide/video: **2 ธันวาคม 2026, 09:00** ([requirements](requirements.md))

| # | ขั้น | สถานะ | งานย่อยที่ยังค้าง |
|---|---|---|---|
| 0 | Bench เดิม: sketch เซนเซอร์, broker Pi, ซิม | `implemented` / บางส่วน `tested` (compile, mock, sim) | รัน sketch บนบอร์ดจริง — ดู [history](history.md) |
| 1 | ยืนยันรุ่น Pi/ESP32/กล้อง/driver, กระแสมอเตอร์, แหล่งไฟ; ทดสอบกล้อง CSI, serial port, I²C แยกกันบนโต๊ะ | pending | ทั้งหมด |
| 2 | sensor acquisition บน ESP32 + บริการเซนเซอร์ Pi; serial bridge + สัญญา MQTT ด้วย mock ก่อน | proposed | firmware NDJSON, `gateway/serial_bridge`, `gateway/sensors`, ปรับ ACL broker |
| 3 | ฝึก/export/ประเมิน CNN; ทดสอบ inference สดจาก CSI บน Pi | proposed | dataset, `training/`, `gateway/vision` |
| 4 | ทดสอบไฟและแชสซี; driver มอเตอร์ + failsafe ภายใน (ยกล้อก่อน แล้ววิ่งช้าบนพื้น) | proposed | เลือก driver/GPIO, wiring, cutoff |
| 5 | mission manager, เลือกภารกิจด้วย IR, ยืนยันเป้าหมาย, navigation แบบมีขอบเขต; ทดสอบกรณีล้มเหลว | proposed | `gateway/navigation` |
| 6 | เชื่อม ThingsBoard, เก็บ telemetry จริงและประเมินผล, เตรียม slide/video | proposed | `gateway/cloud_sync`, dashboard |

## โครงรีโปเป้าหมาย (proposed)

```text
firmware/rover_v1/       # ports.hpp, wire codec, SafetyController         — มีแล้ว (portable C++, ยังไม่มี HAL)
gateway/rover_v1/        # contract, bridge, adapters, mission, events, cloud — มีแล้ว (แทน serial_bridge/ ฯลฯ)
gateway/sensors/         # BMP280, IR decoder                               — ยังไม่มี
gateway/camera/          # Picamera2 capture                                — มี record_wall.py
gateway/vision/          # OpenCV ROI + CNN inference                       — ยังไม่มี
gateway/navigation/      # planner, mission state machine                   — ยังไม่มี
gateway/cloud_sync/      # ThingsBoard publisher, buffer                    — ยังไม่มี
gateway/mosquitto/       # broker + ACL                                     — ตอนนี้คือ gateway/install-broker.py
training/                # dataset, training, export (laptop)               — ยังไม่มี
shared/rover_v1/         # serial schema, MQTT topics, classes, fixtures      — มีแล้ว
simulator/               # mock data, ไม่ขับมอเตอร์จริง                    — ตอนนี้คือ gateway/sim
tests/                   # unit, bench, integration, evaluation             — มี bench sketch 01–10
docs/                    # wiring, setup, architecture, results             — มี
```

ยังไม่ได้ย้ายไฟล์ตามโครงนี้ — การย้าย (`gateway/sim` → `simulator/` ฯลฯ) เป็นการตัดสินใจที่ค้างอยู่ใน [open-questions](open-questions.md)
