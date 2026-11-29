---
id: vl53l0x
name: VL53L0X
type: sensor
role: ระยะด้านหน้า, ตรวจกำแพง/ทางตัน, ระยะปลอดภัย
location: esp32-node
interface: i2c
i2c_address: "0x29"
design: proposed
implementation: "tests/03_vl53l0x_test — tested (compile) บน ESP32-C3; ยังไม่ทดสอบกับฮาร์ดแวร์"
sources: [../raw/2026-11-29-rover-architecture.md, ../../docs/wiring.md, ../../tests/03_vl53l0x_test/03_vl53l0x_test.ino]
updated: 2026-11-29
---

# VL53L0X — Time-of-Flight distance sensor

## หน้าที่ในรถ
วัดระยะจากหน้ารถถึงสิ่งกีดขวาง (กรวย ~25°) ใช้ทั้งตัดสินใจนำทาง (หยุดก่อนสิ่งกีดขวาง, scan ทีละ 25° เพื่อวัดทิศอื่นด้วยการหมุน — มองข้าง/หลังพร้อมกันไม่ได้) และเป็นอินพุต safety ภายใน ESP32; > ~2 m รายงาน `out_of_range` (invalid) ซึ่ง navigation ถือว่า "ไม่มีหลักฐาน" ไม่ใช่ "โล่ง" (open question #26)
สาธิต: วิ่งเข้าหากำแพงแล้วหยุดก่อนชน, สแกนหาทิศทางอื่น (T03)
ToF ตัวเดียวด้านหน้า**วัดระยะด้านข้างพร้อมกันไม่ได้** — ดู [navigation](../navigation.md)

## การต่อสาย (ESP32-C3 SuperMini — ใช้กับ bench sketch)
| ขาโมดูล | ESP32-C3 |
|---|---|
| SDA | GPIO6 |
| SCL | GPIO7 |
| GND | GND ร่วม |
| VIN | ตามป้าย breakout ที่รองรับ 3.3 V |

I²C 100 kHz ร่วมกับ [MPU6050](mpu6050.md) ถ้าเปลี่ยนเป็น ESP32 DevKit V1 ต้องทำ pin map ใหม่

## ข้อมูลที่ได้
`distance_mm` + `valid` (valid เมื่อ driver คืน 0 และ `RangeStatus == 0`) — ค่าไม่ valid ส่ง `null`, ห้ามปลอมระยะ

## MQTT / Serial
NDJSON `type:"telemetry"` → `samples.distance` (mm, 0–4000, invalid = null + reason) → bridge → `rover/v1/node/distance` `{distance_mm, valid, sample_ms, reason}` ([communication](../architecture/communication.md)) · อัตราเสนอ 10–20 Hz

## สิ่งที่มีในรีโป
[tests/03_vl53l0x_test](../../tests/03_vl53l0x_test/03_vl53l0x_test.ino) — `Adafruit_VL53L0X` อ่านทุก 200 ms พิมพ์ข้อความ (ยังไม่ใช่ NDJSON)

## ข้อควรระวัง
ตรวจว่า SDA/SCL ไม่ถูกดึงขึ้นเกิน 3.3 V; ระยะ/ความแม่นขึ้นกับสีและวัสดุผนังจริง

## ยังต้องยืนยัน
ผลจากฮาร์ดแวร์จริง, threshold ระยะหยุด (ต้องวัดระยะเบรกที่ความเร็วจริง)
