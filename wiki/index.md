# Rover Wiki — Index

wiki ความรู้ของโปรเจกต์ **Autonomous Symbol Search Rover** ที่ LLM ดูแล — กติกาและคำจำกัดความสถานะ (`proposed` / `implemented` / `tested` / `pending` / `legacy`) อยู่ใน [AGENTS.md](AGENTS.md)

## ภาพรวม
- [overview](overview.md) — แนวคิด, เป้าหมาย 3 คลาส, แผนภาพสถาปัตยกรรม, แบ่งหน้าที่ ESP32/Pi/Cloud
- [requirements](requirements.md) — ขอบเขต in/out/deferred, rubric 25 คะแนน, กำหนดส่ง 2 ธ.ค. 2026
- [roadmap](roadmap.md) — 6 ขั้นงานและโครงรีโปเป้าหมาย
- [open-questions](open-questions.md) — สิ่งที่ยังต้องตัดสินใจ/วัดจริง

## Architecture
- [decisions](architecture/decisions.md) — ADR-01 ถึง ADR-09
- [communication](architecture/communication.md) — USB Serial NDJSON, MQTT topics, ThingsBoard
- [power](architecture/power.md) — รางไฟมอเตอร์แยกจากไฟ Pi, กติกาความปลอดภัย

## AI และ Navigation
- [vision-pipeline](ai/vision-pipeline.md) — OpenCV ROI + CNN 64×64, ข้อมูล, การประเมิน
- [navigation](navigation.md) — reactive search v1b (ไม่ใช่เขาวงกต), state machine 15 states, safety การหมุน, ปุ่มรีโมต

## Sensors
- [VL53L0X](sensors/vl53l0x.md) — ToF ระยะหน้า (กรวย 25°, > 2 m = out_of_range) · ESP32 · I²C 0x29
- [MPU6050](sensors/mpu6050.md) — IMU, roll/pitch, heading increment · ESP32 · I²C 0x68/0x69
- [KY-018](sensors/ky-018.md) — LDR แสงสัมพัทธ์ · ESP32 · ADC
- [KY-032](sensors/ky-032.md) — IR proximity, safety สำรอง · ESP32 · GPIO
- [BMP280](sensors/bmp280.md) — อุณหภูมิ/ความกด · Pi · I²C 0x76/0x77
- [KY-022](sensors/ky-022.md) — ตัวรับรีโมต IR เลือกภารกิจ · Pi · GPIO17
- [Camera](sensors/camera.md) — Pi Camera CSI สำหรับ AI

## Hardware
- [actuators](hardware/actuators.md) — 4WD skid-steer, driver ×2, ตัวเลือกบอร์ด ESP32, servo (deferred)

## Testing และประวัติ
- [testing](testing.md) — acceptance tests T01–T10 และผลที่มีจริง
- [history](history.md) — งานที่ทำแล้วรายคอมมิตพร้อมหลักฐาน
- [legacy](legacy.md) — การตัดสินใจที่ถูกแทนที่

## สัญญาและหลักฐาน v1 (นอก wiki)
- [rover-v1-interfaces](../docs/rover-v1-interfaces.md) — สัญญา v1 ที่ใช้จริง (interface, serial, MQTT, work packages)
- [rover-v1-progress](../docs/rover-v1-progress.md) — ผลรันจริงของแต่ละ slice
- [gateway-v1](../docs/gateway-v1.md) — Pi gateway: serial → MQTT → ThingsBoard, วิธีรัน, กติกาความปลอดภัย
- [navigation-v1](../docs/navigation-v1.md) — reactive navigation, simulator, vision adapters, benchmark (simulation)
- [thingsboard-setup](../docs/thingsboard-setup.md) — ตั้งค่า device บน ThingsBoard

## Raw sources
- [2026-11-29-rover-architecture](raw/2026-11-29-rover-architecture.md) — สถาปัตยกรรม PoC ล่าสุด (แหล่งหลัก)
- [2026-11-29-sensor-spec](raw/2026-11-29-sensor-spec.md) — รายการเซนเซอร์และอุปกรณ์รุ่นก่อน

## ภาพ diagram
[docs/diagrams](../docs/diagrams/README.md) — PNG + Mermaid source
