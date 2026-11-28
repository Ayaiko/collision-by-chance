---
id: testing
type: testing
sources: [raw/2026-11-29-rover-architecture.md, ../docs/environment-report.md, ../gateway/sim/README.md, ../gateway/voice/README.md, ../gateway/gesture/README.md]
updated: 2026-11-29
---

# Testing

## Acceptance tests ของสถาปัตยกรรมใหม่ (T01–T10)
ทุกข้อยัง **pending** — ผลที่คาดไว้คือสิ่งที่ต้องพิสูจน์ ไม่ใช่สิ่งที่ผ่านแล้ว

| ID | ทดสอบ | ผลที่ต้องเห็น | สถานะ | ของที่มีอยู่ช่วยได้ |
|---|---|---|---|---|
| T01 | 4 เซนเซอร์ ESP32 + 2 เซนเซอร์ Pi | ค่าจริง หน่วยถูก ที่อยู่ I²C ถูก | pending | sketch `tests/02–08` (compile ผ่าน, ยังไม่รันบนฮาร์ดแวร์); BMP280/KY-022 ต้องเขียนใหม่ฝั่ง Pi |
| T02 | USB Serial bridge / ข้อมูลเสีย | รับ telemetry, ปฏิเสธเฟรมเสีย, reconnect ปลอดภัย | pending | — |
| T03 | กำแพงหน้า / สิ่งกีดขวางกะทันหัน | หยุดเองก่อนชน, log ToF/KY-032 | pending | กฎหยุดใน `gateway/sim` (sim) |
| T04 | อุโมงค์มืด / ทางลาด | การตอบสนองแสง/IMU และโหมดระวัง | pending | — |
| T05 | BMP280 / รีโมต IR | ข้อมูลสภาพแวดล้อมสด, รหัสเลือกภารกิจ/หยุดแยกกันได้ | pending | — |
| T06 | 3 เป้าหมาย + ตัวลวง | เลือกภารกิจถูก, ปฏิเสธตัวลวง, หยุดที่เป้าหมายที่ยืนยัน | pending | — |
| T07 | กล้องหรือ serial หลุด | safe hold/stop, ไม่ replay คำสั่งเก่า | pending | watchdog/lease ใน `gateway/sim` (sim) |
| T08 | cloud ล่มและกลับมา | ภารกิจในรถไม่กระทบ, buffer แล้ว sync ต่อ | pending | — |
| T09 | MQTT + dashboard | ข้อมูลจริงจาก ≥ 3 source topic และเรียกย้อนหลังได้ | pending | — |
| T10 | ไฟ/น้ำหนักบรรทุก | 4 มอเตอร์แบกได้, ไม่ brownout/ร้อนเกิน/กระแสอันตราย | pending | — |

ระดับการทดสอบที่ควรไล่: unit → mock/sim → bench (ยกล้อ) → floor (ความเร็วต่ำ) → mission

## ผลทดสอบที่มีจริงแล้ว (ก่อนสถาปัตยกรรมใหม่)
รายละเอียดใน [history](history.md) — สรุป:

| สิ่งที่ทดสอบ | ระดับ | ผล | แหล่ง | ยังใช้ได้กับแบบใหม่? |
|---|---|---|---|---|
| คอมไพล์ sketch 10 ชุดสำหรับ ESP32-C3 | compile | ผ่านทั้ง 10 | [environment-report](../docs/environment-report.md) | ใช่ สำหรับ 01–08 (เฉพาะถ้าใช้ C3 SuperMini); 09–10 legacy |
| Serial/เซนเซอร์บนบอร์ดจริง | hardware | **ยังไม่ได้ทดสอบ** | environment-report | — |
| Mosquitto + ACL + `ping`/`stop` บน Pi จริง กับ client ESP32 จำลอง | mock | ผ่าน | environment-report | บางส่วน — สัญญา topic เป็น legacy |
| ซิมเว็บ Manual/Auto | sim | Auto หยุดที่ ToF 335 mm, ชน 0 ครั้ง | [sim README](../gateway/sim/README.md) | แนวคิด safety ใช่ |
| ซิมเสียงไทย → ขวดแดง | sim | 5/5 รอบถึงเป้า ไม่ชน, ค่ากลาง 0.87 s (Mac) | [voice README](../gateway/voice/README.md) | ไม่ — legacy |
| ท่ามือ → ซิม | sim (Mac) | ชี้ขึ้น=เดินหน้า, แบมือ/ไม่มีมือ=หยุด | [gesture README](../gateway/gesture/README.md) | ไม่ — นอกขอบเขต |

รัน unit test ที่มีอยู่:
```sh
python3 -m unittest discover -s gateway/sim -v
```
