---
id: requirements
type: requirements
sources: [raw/2026-11-29-rover-architecture.md, raw/2026-11-29-sensor-spec.md]
updated: 2026-11-29
---

# Requirements และเกณฑ์รายวิชา

รายวิชา 2110575 IoT Systems and Digital Solutions, 2026/1 — **ส่ง slide/video: 2 ธันวาคม 2026, 09:00 ทาง myCourseVille**

## ขอบเขต
| | รายการ |
|---|---|
| **ทำ (PoC)** | 3 เป้าหมายคงที่, 6 โมดูลเซนเซอร์, กล้อง, 4 มอเตอร์, นำทางอัตโนมัติในรถ, AI inference บน Pi, MQTT, time-series telemetry, dashboard สด/ย้อนหลัง, การประเมินผล |
| **ไม่ทำ (PoC แรก)** | โดรน, FlyVis, สั่งด้วยท่ามือ, จับคู่ภาพใด ๆ ก็ได้, LLM navigation, SLAM, reinforcement learning, สั่งมอเตอร์จาก cloud, ระบุตำแหน่งระดับเซนติเมตร, แผนที่ 3D |
| **เลื่อนไป** | SG90 servo 360°, ภารกิจหลายเป้าหมาย, สถาปัตยกรรมสตรีมกล้องแบบอื่น — ไม่ต้องใช้มอเตอร์/ใบพัดโดรนเดิม |

## เกณฑ์รายวิชา (25 คะแนน) — หลักฐานที่ต้องผลิต
สถานะทุกแถวตอนนี้: ยังไม่มีหลักฐาน (คะแนนที่วางแผน ไม่ใช่คะแนนที่ได้)

| เกณฑ์ | คะแนน | หลักฐาน | หน้าเกี่ยวข้อง |
|---|---:|---|---|
| 1–5 sensors + actuator | 5 | 6 โมดูล หลายชนิดการรับรู้, I²C, ESP32 4 ตัว, Pi 2 ตัว, 4 มอเตอร์ที่ทำงานจริง — ยืนยันการนับกับผู้สอน | [overview](overview.md), [actuators](hardware/actuators.md) |
| 6 camera/video | 1 | ภาพจริงจากกล้อง CSI บน Pi | [camera](sensors/camera.md) |
| 7.1 image features | 1 | pipeline ROI ด้วย OpenCV | [AI](ai/vision-pipeline.md) |
| 7.2 AI service | 1 | CNN inference service จริง — ยืนยันว่าต้องเป็น service ภายนอกหรือไม่ | [AI](ai/vision-pipeline.md) |
| 8 ภาพมีผลต่อพฤติกรรม | 1 | เป้าหมายถูก → หยุด/ตรวจ/จบภารกิจ; ผิด → วิ่งต่อ | [navigation](navigation.md) |
| 9.1 quantitative | 1 | FPS, accuracy, latency, ผลภารกิจที่วัดจริง | [AI](ai/vision-pipeline.md#การประเมิน-เกณฑ์-9192) |
| 9.2 qualitative | 1 | กรณีสำเร็จและล้มเหลว | |
| 10 MQTT | 3 | demo publish/subscribe สด ≥ 3 source topic พร้อมอธิบาย | [communication](architecture/communication.md) |
| 11 server | 1 | broker/processing บน Pi + cloud ingestion | |
| 12 time-series DB | 1 | ThingsBoard เก็บและเรียกย้อนหลัง — ยืนยันว่ารับ managed platform | |
| 13 dashboard | 2 | กราฟสดและย้อนหลังจากค่าที่วัดจริง | |
| 14 presentation | 5 | วัตถุประสงค์ + SDGs 2–3 ข้อ, สถาปัตยกรรม, I/O, จุดแข็ง/ข้อจำกัด, เทียบหุ่นยนต์สำรวจ/การศึกษาเชิงพาณิชย์ | |
| 15 video ~5 นาที | 2 | สาธิตฮาร์ดแวร์ แอป และการทำงานของระบบจริง | |

SDGs ที่เสนอ: 9 (นวัตกรรม), 11 (ชุมชนยืดหยุ่น), อาจเพิ่ม 3 (สุขภาพ) ถ้านำเสนอเป็น use case สำรวจภัยพิบัติ — เป็นต้นแบบเพื่อการศึกษา ไม่ใช่หุ่นยนต์กู้ภัยที่รับรองแล้ว

## Non-functional requirements (จาก ADR)
- safety ต้องไม่ขึ้นกับ AI, MQTT หรือ Internet ([ADR-04](architecture/decisions.md))
- ภารกิจในรถต้องทำงานได้เมื่อไม่มี Internet ([ADR-07](architecture/decisions.md))
- ไม่มีการสั่งมอเตอร์จาก cloud; ไม่เก็บ credential ใน Git
- ไม่ปลอมค่าเซนเซอร์ — ใช้ `null` + `valid:false`
