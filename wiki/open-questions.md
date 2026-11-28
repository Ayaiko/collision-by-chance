---
id: open-questions
type: tracking
updated: 2026-11-29
---

# เรื่องที่ยังต้องตัดสินใจหรือวัดจริง

## ปิดแล้ว
- ~~ตำแหน่ง KY-018 และ BMP280~~ → ปิดด้วย [ADR-08](architecture/decisions.md): KY-018 อยู่ ESP32, BMP280 อยู่ Pi (2026-11-29)

## ฮาร์ดแวร์
1. **รุ่น Raspberry Pi / RAM / OS** — มีผลกับ CSI connector, กำลังไฟ, ความเร็ว inference (เคยทดสอบ broker บน Pi Debian 13 arm64 แต่ไม่ได้บันทึกรุ่น)
2. **รุ่นกล้องและสายแพ** ที่เข้ากับ Pi
3. **ESP32 รุ่นสุดท้าย**: C3 SuperMini (sketch ปัจจุบันใช้) หรือ ESP32 DevKit V1 (GPIO มากกว่า) — ถ้าเปลี่ยน ต้องทำ pin map ใหม่ ห้ามใช้ขา SuperMini ตรง ๆ
4. **Motor driver** รุ่นไหน (dual H-bridge ×2) และกระแสมอเตอร์ที่วัดได้
5. **แบต/regulator/fuse** และน้ำหนักบรรทุกที่รถแบกได้
6. **Localization**: เพิ่ม wheel encoder หรือป้าย ID ทางแยกหรือไม่ — จำเป็นสำหรับ backtracking ที่เชื่อถือได้

## ค่าที่ต้องวัด
7. รหัส IR จริงของรีโมต
8. active level ของ KY-032, ค่าแสงสว่าง/มืดของ KY-018 (+ ต้องลดแรงดันเข้า ADC ไหม), ที่อยู่ MPU6050 จริง
9. threshold ระยะหยุด, เกณฑ์เอียง, confidence threshold และหน้าต่างยืนยันหลายเฟรม
10. FPS/latency ของ inference บน Pi จริง

## กับผู้สอน
11. การนับประเภทเซนเซอร์/แพลตฟอร์ม (ESP32 4 + Pi 2)
12. เกณฑ์ 7.2 ต้องเป็น AI service ภายนอกหรือไม่
13. ThingsBoard (managed) นับเป็น server/time-series DB ตามเกณฑ์ 11–12 ได้ไหม

## Cloud / repo
14. สถานะบัญชี ThingsBoard และ device `rover01`, `gateway01`
15. จะย้ายไฟล์ตามโครงรีโปใหม่ไหม (`gateway/sim` → `simulator/`, `install-broker.py` → `gateway/mosquitto/`, สร้าง `firmware/esp32/`, `shared/`, `training/`)
16. จะเก็บ, ย้ายไป `legacy/`, หรือลบ `gateway/gesture`, `gateway/voice`, `tests/09`, `tests/10` และ `roverctl.py` — ตอนนี้ติดป้าย legacy ไว้เฉย ๆ
