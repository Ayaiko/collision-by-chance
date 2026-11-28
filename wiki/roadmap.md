---
id: roadmap
type: roadmap
sources: [raw/2026-11-29-rover-architecture.md]
updated: 2026-11-29
---

# Development roadmap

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
firmware/esp32/          # sensors, NDJSON, motor controller, safety      — ยังไม่มี (มีแค่ firmware/.gitkeep)
gateway/serial_bridge/   # serial ↔ MQTT                                    — ยังไม่มี
gateway/sensors/         # BMP280, IR decoder                               — ยังไม่มี
gateway/camera/          # Picamera2 capture                                — มี record_wall.py
gateway/vision/          # OpenCV ROI + CNN inference                       — ยังไม่มี
gateway/navigation/      # planner, mission state machine                   — ยังไม่มี
gateway/cloud_sync/      # ThingsBoard publisher, buffer                    — ยังไม่มี
gateway/mosquitto/       # broker + ACL                                     — ตอนนี้คือ gateway/install-broker.py
training/                # dataset, training, export (laptop)               — ยังไม่มี
shared/                  # serial/MQTT schemas, class mapping               — ยังไม่มี
simulator/               # mock data, ไม่ขับมอเตอร์จริง                    — ตอนนี้คือ gateway/sim
tests/                   # unit, bench, integration, evaluation             — มี bench sketch 01–10
docs/                    # wiring, setup, architecture, results             — มี
```

ยังไม่ได้ย้ายไฟล์ตามโครงนี้ — การย้าย (`gateway/sim` → `simulator/` ฯลฯ) เป็นการตัดสินใจที่ค้างอยู่ใน [open-questions](open-questions.md)
