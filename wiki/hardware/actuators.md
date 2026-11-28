---
id: actuators
type: hardware
design: proposed
implementation: "ยังไม่มีโค้ดขับมอเตอร์ — sketch ทั้งหมดไม่มี output pin สำหรับมอเตอร์"
sources: [../raw/2026-11-29-rover-architecture.md, ../raw/2026-11-29-sensor-spec.md]
updated: 2026-11-29
---

# Actuator และบอร์ดควบคุม

ขับแบบ **4WD differential / skid-steer** — ข้างละ 2 มอเตอร์ ไม่ต้องใช้ servo เลี้ยว ([ADR-09](../architecture/decisions.md))
ESP32 เป็นเจ้าของการขับมอเตอร์และ safety ([ADR-04](../architecture/decisions.md))

| อุปกรณ์ | จำนวน | สถานะ | หมายเหตุ |
|---|---|---|---|
| TT TGP gear motor (3–6 V ตามตระกูลรุ่นที่ระบุ) | 4 | proposed | เดินหน้า, หยุด, เลี้ยวซ้าย/ขวา, ถอยเมื่อยืนยันว่าปลอดภัย |
| Dual H-bridge driver | 2 | pending — ยังไม่เลือกรุ่น | ขับ 4 channel แยกกัน; ทดสอบทิศ/กระแสโดยยกล้อก่อน |
| ESP32-C3 SuperMini **หรือ** ESP32 DevKit V1 | 1 | pending | DevKit V1 ดีกว่าถ้าต้องการ GPIO เพิ่ม; ห้ามใช้ pin map ของ SuperMini ตรง ๆ บน DevKit |
| Raspberry Pi | 1 | pending — ยังไม่ระบุรุ่น | ติดบนรถ ([ADR-01](../architecture/decisions.md)) |
| แหล่งไฟ | 2 ราง | pending | แบตมอเตอร์ + ไฟ 5 V แยกให้ Pi — ดู [power](../architecture/power.md) |
| SG90 Servo 360° | 1 | **deferred** | ไม่อยู่ใน PoC แรก |

## กติกาการควบคุม
- คำสั่งจาก Pi เป็น `FORWARD`/`STOP`/... + `speed_pct` + `ttl_ms` (ค่า 25 และ 300 เป็นค่าทดสอบเริ่มต้นที่เสนอ ไม่ใช่ค่าที่วัดแล้ว)
- เริ่มแบบ disarmed; driver disabled เป็นค่าเริ่มต้นตอนบูต/รีเซ็ต
- ไม่มี encoder → `actual_action` คือคำสั่งที่ใช้จริง ไม่ใช่ความเร็วล้อที่วัดได้
- หลีกเลี่ยงการถอย/หมุนอัตโนมัติในที่ที่ยังไม่ยืนยันระยะ

## ยังต้องยืนยัน
รุ่น driver และ GPIO/PWM, กระแส stall, ความร้อน driver, สมดุลแชสซี, น้ำหนักบรรทุก (T10)
