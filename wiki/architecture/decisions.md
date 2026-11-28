---
id: decisions
type: architecture
design: proposed
sources: [../raw/2026-11-29-rover-architecture.md]
updated: 2026-11-29
---

# Architectural Decision Records (ADR)

ทุก ADR มีสถานะ **proposed** (แบบล่าสุดที่ตกลง) จนกว่าจะผ่านเงื่อนไขที่ระบุ — การตัดสินใจเดิมที่ถูกแทนที่อยู่ใน [legacy](../legacy.md)

| ID | การตัดสินใจ | เหตุผล / เงื่อนไข | สิ่งที่ต้องพิสูจน์ |
|---|---|---|---|
| ADR-01 | Raspberry Pi และ ESP32 ติดบนรถทั้งคู่ | ไม่ต้องสตรีมวิดีโอไร้สาย | น้ำหนักบรรทุก, แรงบิดมอเตอร์, ไฟเลี้ยง (T10) |
| ADR-02 | กล้อง CSI ต่อ Pi โดยตรง | กล้องที่มีอยู่, ใช้ Picamera2 ถ้ารองรับ, ไม่ใช้ ESP32-CAM | รุ่นกล้อง/สายแพเข้ากับรุ่น Pi |
| ADR-03 | ESP32 ↔ Pi ผ่าน USB Serial | integrate ง่ายกว่า GPIO UART, ไม่ต้องตั้ง IP | GPIO UART เป็น fallback เท่านั้น |
| ADR-04 | ESP32 เป็นเจ้าของการขับมอเตอร์และ safety ภายใน | safety ต้องไม่ขึ้นกับ AI, MQTT หรือ Internet | ทดสอบหยุดเองโดยไม่รอ Pi (T03, T07) |
| ADR-05 | Pi เป็นเจ้าของ perception, mission logic, navigation | Pi อ่าน 2 เซนเซอร์และรัน broker ด้วย | — |
| ADR-06 | Hybrid OpenCV + CNN เล็ก, inference บน Pi | เหมาะกับทรัพยากรจำกัด, ฝึกบน laptop | benchmark FPS บน Pi จริง |
| ADR-07 | Mosquitto บน Pi, ThingsBoard Cloud สำหรับ monitoring | แยก control ในรถออกจาก cloud, **ไม่มี cloud RPC สั่งมอเตอร์** | T08 cloud outage |
| ADR-08 | แบ่งเซนเซอร์: 4 บน ESP32, 2 บน Pi | ใช้ 6 โมดูลที่มี โดยไม่ต้องเพิ่ม ADC ให้ Pi | ยืนยันนิยามแพลตฟอร์มกับผู้สอน |
| ADR-09 | ขับแบบ 4WD differential/skid-steer | ข้างละ 2 มอเตอร์, ไม่ต้องใช้ servo เลี้ยว | เลือก driver และ GPIO หลังตรวจฮาร์ดแวร์ |

## ผลกระทบต่อของเดิม
- ADR-03 + ADR-07 → ESP32 **ไม่ต่อ Wi-Fi/MQTT โดยตรง**แล้ว: `tests/09_wifi_test`, `tests/10_mqtt_test` และ [docs/legacy/mqtt-wifi-bench.md](../../docs/legacy/mqtt-wifi-bench.md) เป็น legacy
- ADR-08 → ปิดข้อขัดแย้งตำแหน่ง KY-018 (ESP32) และ BMP280 (Pi) ที่เคยอยู่ใน open-questions
- ADR-01 → ค่าประมาณแบต 3,000–4,000 mAh เดิมคิดโดยไม่มี Pi บนรถ ใช้ไม่ได้แล้ว ([power](power.md))
