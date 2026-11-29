---
id: overview
type: overview
design: proposed
sources: [raw/2026-11-29-rover-architecture.md, raw/2026-11-29-sensor-spec.md]
updated: 2026-11-29
---

# Autonomous Symbol Search Rover — ภาพรวม

> สถาปัตยกรรมในหน้านี้เป็น **แบบ PoC ที่เสนอ (proposed)** ยังไม่ใช่ผลการ integrate จริง ดูสิ่งที่ทำแล้วใน [history](history.md)

รถหุ่นยนต์สี่ล้อวิ่งอัตโนมัติใน **พื้นที่ในอาคารที่ไม่รู้จักและไม่มีโครงสร้าง** (สิ่งกีดขวางวางสุ่ม, ปิดล้อม ราบ มีคนคุม) เพื่อหาเป้าหมายที่เลือก — สัญลักษณ์ 3 แบบหรือขวด — โดยไม่รู้ตำแหน่งล่วงหน้า (แก้ข้อกำหนด 2026-11-29: ไม่ใช่เขาวงกต ไม่มีทางแยก/grid/marker; ดู [navigation](navigation.md))
ผู้ใช้เลือกภารกิจด้วยรีโมต IR → รถสำรวจและหลบสิ่งกีดขวาง → AI จำแนกสัญลักษณ์ → หยุดเมื่อยืนยันว่าพบ → ส่งข้อมูลเซนเซอร์และผลภารกิจขึ้น ThingsBoard

**แนวคิดหลัก:** การนำทางแบบ classical ตัดสินว่ารถไปทางไหนได้ ส่วน AI ขนาดเล็กตัดสินว่าสิ่งที่เห็นตรงกับเป้าหมายหรือไม่

## เป้าหมาย PoC (3 คลาส + unknown)

| Class ID (proposed) | Label | เป้าหมาย |
|---|---|---|
| 0 | `green_circle` | วงกลมสีเขียว |
| 1 | `red_triangle` | สามเหลี่ยมสีแดง |
| 2 | `blue_square` | สี่เหลี่ยมสีน้ำเงิน |
| 3 | `unknown` | ภาพอื่น / ไม่ใช่สัญลักษณ์ที่กำหนด |

หนึ่งภารกิจหาหนึ่งเป้าหมาย Class ID ต้องตรงกับโมเดลที่ฝึกจริง — ดู [ai/vision-pipeline](ai/vision-pipeline.md)

## สถาปัตยกรรม

![System overview](../docs/diagrams/system-overview.png)

Mermaid ด้านล่างแก้ได้ใน wiki; ภาพ PNG อยู่ใน [docs/diagrams](../docs/diagrams/README.md)

```mermaid
flowchart TB
    OP[Operator / IR remote] -->|IR| IR
    subgraph ROVER[Rover — onboard ทั้งหมด]
        CAM[CSI camera] -->|CSI| PI
        BMP[BMP280] -->|I2C| PI
        IR[KY-022] -->|GPIO| PI
        subgraph PI[Raspberry Pi — Gateway + Edge AI]
            direction TB
            V[Picamera2 + OpenCV + CNN]
            NAV[Mission manager + navigation]
            MQ[Mosquitto local]
            BR[USB Serial bridge]
            SYNC[Cloud sync + buffer]
        end
        PI <-->|USB Serial NDJSON| ESP
        subgraph ESP[ESP32 — Sensor Node]
            SAFE[Sensors + local safety + motor PWM]
        end
        S1[VL53L0X] -->|I2C| ESP
        S2[MPU6050] -->|I2C| ESP
        S3[KY-018] -->|ADC| ESP
        S4[KY-032] -->|GPIO| ESP
        ESP --> DRV[2 × motor driver] --> M[4 × TT motor]
    end
    PI -->|HTTPS / MQTT over TLS| TB[ThingsBoard Cloud: time-series + dashboard]
```

แผนภาพเต็มอยู่ใน [docs/architecture.md §3](../docs/architecture.md)

## แบ่งหน้าที่

| ส่วน | รับผิดชอบ | หน้าเกี่ยวข้อง |
|---|---|---|
| **ESP32** (Sensor Node, บนรถ) | 4 เซนเซอร์, ขับมอเตอร์, safety + watchdog ภายใน | [VL53L0X](sensors/vl53l0x.md), [MPU6050](sensors/mpu6050.md), [KY-018](sensors/ky-018.md), [KY-032](sensors/ky-032.md), [actuators](hardware/actuators.md) |
| **Raspberry Pi** (Gateway, บนรถ) | 2 เซนเซอร์, กล้อง CSI, OpenCV + CNN, mission/navigation, Mosquitto, cloud sync | [BMP280](sensors/bmp280.md), [KY-022](sensors/ky-022.md), [Camera](sensors/camera.md), [navigation](navigation.md) |
| **ESP32 ↔ Pi** | USB Serial 115200 8N1, NDJSON | [communication](architecture/communication.md) |
| **ThingsBoard Cloud** | เก็บ telemetry แบบ time-series, dashboard สด/ย้อนหลัง | [communication](architecture/communication.md#3-thingsboard-cloud) |

## ตารางเซนเซอร์

| อุปกรณ์ | หน้าที่ | อยู่ที่ | Interface | MQTT topic |
|---|---|---|---|---|
| [VL53L0X](sensors/vl53l0x.md) | ระยะหน้า, ทางตัน, ระยะปลอดภัย | ESP32 | I²C 0x29 | `rover/v1/node/distance` |
| [MPU6050](sensors/mpu6050.md) | ความเร่ง, อัตราหมุน, roll/pitch | ESP32 | I²C 0x68/0x69 | `rover/v1/node/motion` |
| [KY-018](sensors/ky-018.md) | แสงสัมพัทธ์, อุโมงค์มืด | ESP32 | ADC | `rover/v1/node/light` |
| [KY-032](sensors/ky-032.md) | สิ่งกีดขวางระยะประชิด (safety สำรอง) | ESP32 | GPIO | `rover/v1/node/obstacle` |
| [BMP280](sensors/bmp280.md) | อุณหภูมิ, ความกดอากาศ | Pi | I²C 0x76/0x77 | `rover/v1/gateway/environment` |
| [KY-022](sensors/ky-022.md) | รับรีโมต IR เลือกภารกิจ/เริ่ม/หยุด | Pi | GPIO | `rover/v1/gateway/ir` |
| [Camera](sensors/camera.md) | ภาพสัญลักษณ์ | Pi | CSI | `rover/v1/ai/detection` |

ESP32 4 ตัว + Pi 2 ตัว = 6 โมดูล, I²C 3 ตัว (VL53L0X, MPU6050, BMP280) — การนับตามเกณฑ์ยังต้องยืนยันกับผู้สอน

## อ่านต่อ
[ADR](architecture/decisions.md) · [การสื่อสาร](architecture/communication.md) · [ไฟเลี้ยง](architecture/power.md) · [AI](ai/vision-pipeline.md) · [navigation](navigation.md) · [requirements](requirements.md) · [testing](testing.md) · [roadmap](roadmap.md) · [legacy](legacy.md)
