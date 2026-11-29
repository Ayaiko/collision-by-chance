---
id: open-questions
type: tracking
updated: 2026-11-29
---

# เรื่องที่ยังต้องตัดสินใจหรือวัดจริง

## ปิดแล้ว
- ~~#18 CI ยังไม่เคยรันบน GitHub~~ → ผ่านแล้ว [run 46216181368](https://github.com/Ayaiko/collision-by-chance/actions/runs/46216181368) รวม g++ `-Wshadow -Wconversion` (2026-11-29)
- ~~#22 ลำดับการ merge~~ → ผู้ใช้สั่ง fast-forward `main` ไปที่ `42d44a9` (รวมทั้งสอง branch) 2026-11-29
- ~~#14 สถานะบัญชี ThingsBoard และ device~~ → instance `https://thingsboard.cloud`; `rover01`, `gateway01` สร้างแล้ว + smoke telemetry accepted (2026-11-29, [ผล](../docs/thingsboard-setup.md))
- ~~ตำแหน่ง KY-018 และ BMP280~~ → ปิดด้วย [ADR-08](architecture/decisions.md): KY-018 อยู่ ESP32, BMP280 อยู่ Pi (2026-11-29)

## ฮาร์ดแวร์
1. **รุ่น Raspberry Pi / RAM / OS** — มีผลกับ CSI connector, กำลังไฟ, ความเร็ว inference (เคยทดสอบ broker บน Pi Debian 13 arm64 แต่ไม่ได้บันทึกรุ่น)
2. **รุ่นกล้องและสายแพ** ที่เข้ากับ Pi
3. **ESP32 รุ่นสุดท้าย**: C3 SuperMini (sketch ปัจจุบันใช้) หรือ ESP32 DevKit V1 (GPIO มากกว่า) — ถ้าเปลี่ยน ต้องทำ pin map ใหม่ ห้ามใช้ขา SuperMini ตรง ๆ
4. **Motor driver** รุ่นไหน (dual H-bridge ×2) และกระแสมอเตอร์ที่วัดได้
5. **แบต/regulator/fuse** และน้ำหนักบรรทุกที่รถแบกได้
6. **Localization**: ไม่จำเป็นสำหรับ reactive search v1b (ไม่มี backtracking/DFS แล้ว); wheel encoder ยังมีประโยชน์ในอนาคตสำหรับ mapping/coverage — ไม่ใช้ป้าย ID ทางแยก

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
14. ~~สถานะบัญชี ThingsBoard~~ — ปิดแล้ว (ดูด้านบน)
15. จะย้ายไฟล์ตามโครงรีโปใหม่ไหม (`gateway/sim` → `simulator/`, `install-broker.py` → `gateway/mosquitto/`, สร้าง `firmware/esp32/`, `shared/`, `training/`)
16. จะเก็บ, ย้ายไป `legacy/`, หรือลบ `gateway/gesture`, `gateway/voice`, `tests/09`, `tests/10` และ `roverctl.py` — ตอนนี้ติดป้าย legacy ไว้เฉย ๆ

## จากการ implement v1 (2026-11-29)
17. เลือกบอร์ด ESP32 สุดท้ายและติดตั้ง toolchain (arduino-cli/PlatformIO) เพื่อ cross-compile `firmware/rover_v1` + เขียน HAL
18. ~~CI บน GitHub~~ — ปิดแล้ว (ดูด้านบน); ค้างเล็กน้อย: อัปเดต actions ที่ยังใช้ Node 20
19. เครื่อง macOS นี้: SDK ค่าเริ่มต้น (27.0) ใหม่กว่า linker — ต้องใช้ `SDKROOT=MacOSX26.5.sdk` หรืออัปเดต Command Line Tools
20. ThingsBoard: plan/quota (rate limit ต่อ device), import dashboard ที่เตรียมไว้แล้วตรวจในบัญชีจริง; ยืนยันว่า revoke API key แล้ว (URL ตอบแล้ว: `https://thingsboard.cloud`)
21. ค่าธรณี bench (350 mm, 300 ms, 15°, 25%, confirm 3 frames/1000 ms, confidence 0.7) ต้อง calibrate จากการวัดจริง
22. ~~ลำดับการ merge~~ — ปิดแล้ว (ดูด้านบน)
23. ~~key ชนกันใน ThingsBoard~~ — แก้ใน mapping (`cloud_map.py`): field ที่ชนเติม prefix ตาม topic เช่น `distance_valid` (ไม่แก้ topic contract) 2026-11-29 — ถ้าทีมอยากได้แบบอื่นเปลี่ยนได้ที่ไฟล์เดียว
24. Pi ต้องเอา config Mosquitto ของ Wi-Fi bench เดิมออกก่อนติดตั้ง v1 (พอร์ต 1883 ชนกัน) — เก็บ legacy ไว้หรือลบบน Pi?
25. รุ่น Pi/OS ที่จะใช้: ต้องมี Python ≥ 3.10 + `paho-mqtt==2.1.0` + `pyserial`; จะรัน gateway เป็น systemd service ไหม

## จาก reactive navigation v1b (2026-11-29)
26. **VL53L0X `out_of_range` = invalid** ตามสัญญา serial และ gate ไม่เดินเข้า reading invalid → ในที่โล่ง > 2 m รถไปได้เฉพาะทิศที่มีวัตถุใน 2 m (benchmark สนาม 4 × 3 m ใช้เวลาเป็นสองเท่าและ timeout มากกว่า) — จะเพิ่ม semantic "ไม่มีเงาสะท้อนภายในระยะ" ที่ผ่าน safety review + version contract ไหม หรือจำกัดขนาดสนาม
27. **Commissioning การหมุน**: วัด swept envelope ของแชสซี (ไม่กลม), pivot drift ของ skid-steer, ทิศแกน gyro (`gyro_sign`), อัตราหมุนต่อ %, ระยะหยุด แล้วเปิด turn ใน firmware/`Gate` แบบมี version — ก่อนหน้านั้นรถจริงทำได้แค่เดินหน้าแล้ว `INCOMPLETE`
28. **โมเดล pretrained สำหรับขวด**: เลือกรุ่น (เช่น SSD-MobileNet COCO ผ่าน OpenCV DNN หรือ TFLite), license, label file + offset + preprocessing จากเอกสารโมเดล, FPS บน Pi — ต้องขออนุญาตดาวน์โหลด; ยังไม่ได้ติดตั้ง OpenCV/numpy ในเครื่องพัฒนา
29. calibrate ค่า navigation: `clear_mm` 450, ความเร็ว 20/12 %, `bump_accel_ms2` 4.0, KY-018 dark threshold 3000 (polarity), `corridor_half_width_mm` 170 จากขนาดรถจริง
30. ผู้สอนยอมรับ "INCOMPLETE/SEARCH_TIMEOUT แทน NOT_FOUND" และการวัดผลแบบ simulation + การทดสอบจริงที่จำกัดไหม
