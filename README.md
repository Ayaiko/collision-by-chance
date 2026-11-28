# Autonomous Symbol Search Rover

รถหุ่นยนต์สี่ล้อที่วิ่งในเขาวงกตเองเพื่อหาสัญลักษณ์เป้าหมายบนกำแพง — ผู้ใช้เลือกเป้าหมายด้วยรีโมต IR, รถสำรวจและหลบสิ่งกีดขวาง, AI บน Raspberry Pi จำแนกสัญลักษณ์, รถหยุดเมื่อยืนยันว่าพบ และส่ง telemetry ขึ้น ThingsBoard
รายวิชา 2110575 IoT Systems and Digital Solutions, 2026/1

**แนวคิดหลัก:** การนำทางแบบ classical ตัดสินว่ารถไปทางไหนได้ ส่วน AI ขนาดเล็กตัดสินว่าสิ่งที่เห็นตรงกับเป้าหมายหรือไม่
เป้าหมาย PoC: `green_circle` · `red_triangle` · `blue_square` (+ คลาส `unknown`)

> **สถานะ:** สถาปัตยกรรมด้านล่างเป็น **แบบ PoC ที่เสนอ** ([docs/architecture.md](docs/architecture.md)) — ตอนนี้มีเพียง bench sketch ของ ESP32 (คอมไพล์ผ่าน แต่ยังไม่รันบนบอร์ดจริง), สคริปต์ broker บน Pi (ทดสอบกับ client จำลอง) และซิมรุ่นก่อน ยังไม่มีการขับมอเตอร์, serial bridge, โมเดล AI หรือ ThingsBoard

## สถาปัตยกรรม

![System overview](docs/diagrams/system-overview.png)

- **ESP32 (Sensor Node, บนรถ):** VL53L0X, MPU6050, KY-018, KY-032 + ขับมอเตอร์ 4 ตัว + safety/watchdog ภายใน — safety ไม่ขึ้นกับ AI, MQTT หรือ Internet
- **Raspberry Pi (Gateway, บนรถ):** BMP280, KY-022, กล้อง CSI, OpenCV + CNN, mission manager/navigation, Mosquitto ในเครื่อง, cloud sync
- **ESP32 ↔ Pi:** USB Serial 115200 8N1, NDJSON ([serial-contract](docs/serial-contract.md))
- **ThingsBoard Cloud:** เก็บ time-series และ dashboard — ไม่มีการสั่งมอเตอร์จาก cloud

| อุปกรณ์ | อยู่ที่ | Interface | MQTT topic |
|---|---|---|---|
| VL53L0X | ESP32 | I²C 0x29 | `rover/node/distance` |
| MPU6050 | ESP32 | I²C 0x68/0x69 | `rover/node/motion` |
| KY-018 | ESP32 | ADC | `rover/node/light` |
| KY-032 | ESP32 | GPIO | `rover/node/obstacle` |
| BMP280 | Pi | I²C 0x76/0x77 | `rover/gateway/environment` |
| KY-022 | Pi | GPIO | `rover/gateway/ir` |
| CSI camera | Pi | CSI | `rover/ai/detection` |

### Data flow (MQTT ในรถ → Cloud)

![MQTT data flow](docs/diagrams/mqtt-data-flow.png)

### AI pipeline

![AI pipeline](docs/diagrams/ai-pipeline.png)

### Mission state machine

![Mission state machine](docs/diagrams/mission-state-machine.png)

### Power

![Power architecture](docs/diagrams/power-architecture.png)

แผนภาพเต็มและ source อยู่ใน [docs/diagrams](docs/diagrams/README.md)

## เอกสาร

| เอกสาร | เนื้อหา |
|---|---|
| [docs/architecture.md](docs/architecture.md) | สถาปัตยกรรมฉบับเต็ม: ADR, hardware, การสื่อสาร, AI, navigation, rubric, acceptance tests |
| [docs/serial-contract.md](docs/serial-contract.md) | สัญญา USB Serial ESP32 ↔ Pi |
| [docs/mqtt-contract.md](docs/mqtt-contract.md) | topic MQTT ในรถ และการส่งขึ้น ThingsBoard |
| [docs/wiring.md](docs/wiring.md) | การต่อสาย bench และ target |
| [docs/environment-report.md](docs/environment-report.md) | ผลตรวจ/คอมไพล์ที่ทำแล้ว (ประวัติ) |
| [docs/troubleshooting.md](docs/troubleshooting.md) | แก้ปัญหา |
| [wiki/](wiki/index.md) | LLM wiki: เซนเซอร์รายตัว, requirements, testing, roadmap, history, legacy, open questions |
| [docs/legacy/](docs/legacy/mqtt-wifi-bench.md) | สัญญาเดิมที่ถูกแทนที่ |

## สถานะของโค้ดในรีโป

| ส่วน | สถานะ |
|---|---|
| `tests/01–08` ESP32-C3 bench sketches | คอมไพล์ผ่าน — **ยังไม่รันบนบอร์ด/เซนเซอร์จริง** |
| `tests/09_wifi_test`, `tests/10_mqtt_test` | คอมไพล์ผ่าน — **legacy** (แบบใหม่ ESP32 ไม่ต่อ Wi-Fi/MQTT เอง) |
| `gateway/install-broker.py` | ทดสอบบน Pi จริงกับ client จำลอง — ต้องปรับ ACL/topic/loopback ตามสัญญาใหม่ |
| `gateway/roverctl.py` | ทดสอบกับ mock — **legacy contract** |
| `gateway/camera/record_wall.py` | มีโค้ด ยังไม่มีผลทดสอบบันทึกไว้ — ใช้เก็บ dataset ได้ |
| `gateway/sim/` | ทดสอบในซิม — legacy prototype (Manual/Auto) |
| `gateway/gesture/`, `gateway/voice/` | ทดสอบในซิม — **legacy, นอกขอบเขต** |
| firmware ESP32, serial bridge, vision/CNN, navigation, cloud sync | **ยังไม่มี (proposed)** |

## ESP32-C3 bench (ใช้ได้ตอนนี้)

ชุดทดสอบ ESP32-C3 SuperMini ใช้ USB CDC ที่ 115200 baud แต่ละโฟลเดอร์ใน `tests/` เป็น Arduino sketch อิสระ

### เริ่มบน Windows

แตกโฟลเดอร์ `rover-hardware` ไว้ข้าง `lab4` เช่น `C:\CEDT3_1\IoT\rover-hardware` จากนั้นเปิด PowerShell ในโฟลเดอร์ใหม่ ถอดไฟมอเตอร์และวงจรขับออกในช่วงทดสอบด้วย USB

```powershell
.\Verify-Windows.ps1
```

คำสั่งนี้ตรวจ Windows, Arduino IDE/CLI, USB, COM, แพ็กเกจ และนิยาม setup/loop ในแล็บเดิม แล้วคอมไพล์ทั้งสิบชุด ไฟล์เดิมใน lab4 ถูกเปิดอ่านอย่างเดียว ไฟล์ผลบน Windows อยู่ใน `.local\windows-*.txt` ถ้าเครื่องใช้โฟลเดอร์แล็บหรือไฟล์ config Arduino อื่น ให้ระบุ `-LabPath` หรือ `-ConfigFile`

เมื่อเสียบ ESP32-C3 ด้วยสาย USB ที่รับส่งข้อมูลได้และปิด Serial Monitor แล้ว ใช้คำสั่งนี้เพื่ออัปโหลดเฉพาะ serial test และเก็บข้อความจริงประมาณ 10 วินาที

```powershell
.\Verify-Windows.ps1 -VerifySerial
```

สคริปต์เลือก USB Serial/JTAG ของ Espressif อัตโนมัติเมื่อมีตัวเดียว ตรวจชิปด้วย esptool ก่อนแฟลช และใช้หมายเลข COM ที่ Windows ตรวจพบ ถ้าเป็น USB bridge หรือมีหลายบอร์ด ให้ระบุ `-Port` ตามรายการ PnP ของบอร์ด การยืนยันผ่านต้องได้ข้อความ `ESP32 is working!` อย่างน้อยสองบรรทัด ไฟล์หลักฐานอยู่ที่ `.local\serial-capture.txt`

### สิ่งที่แต่ละ sketch ทดสอบ

| Sketch | สังเกตผลบน Serial | ในแบบใหม่ |
|---|---|---|
| 01_serial_test | ข้อความซ้ำทุกวินาที | ใช้ต่อ |
| 02_i2c_scanner | ที่อยู่ที่ตอบ ACK และจำนวน bus errors | ใช้ต่อ |
| 03_vl53l0x_test | ระยะมิลลิเมตรและ validity ของตัวอย่าง | ใช้ต่อ (ESP32) |
| 04_mpu6050_test | ความเร่ง m/s² และอัตราการหมุน rad/s | ใช้ต่อ (ESP32) — สัญญาใหม่ใช้ deg/s |
| 05_bmp280_test | ความดัน Pa และอุณหภูมิ °C | ตรวจโมดูลบนโต๊ะ — target อยู่ที่ Pi, สัญญาใหม่ใช้ hPa |
| 06_ky032_test | สถานะ OUT เมื่อทางโล่งและเมื่อมีวัตถุ | ใช้ต่อ (ESP32) |
| 07_ky018_test | ค่า ADC ดิบเมื่อบังและเปิดรับแสง | ใช้ต่อ (ESP32) |
| 08_ky022_test | เฟรม IR จากปุ่มรีโมต | อ่านรหัสรีโมตบนโต๊ะ — target อยู่ที่ Pi |
| 09_wifi_test | สถานะเชื่อมต่อ IP และ RSSI | legacy |
| 10_mqtt_test | heartbeat, telemetry ที่ระบุ validity และการตอบคำสั่งบนโต๊ะ | legacy ([สัญญาเดิม](docs/legacy/mqtt-wifi-bench.md)) |

สแกน I²C ตามด้วยทดสอบทีละเซนเซอร์หลังยืนยันว่าต่อสายแล้ว ([wiring](docs/wiring.md)) สำหรับ sketch เครือข่าย legacy ให้คัดลอก `libraries/RoverConfig/src/rover_secrets.example.h` เป็น `rover_secrets.h` ในโฟลเดอร์เดียวกัน แล้วกรอกข้อมูลเฉพาะเครื่อง (ไฟล์นี้อยู่นอก Git) ใน Arduino IDE ให้ติดตั้งไลบรารีท้องถิ่น RoverConfig ใต้ sketchbook/libraries หรือใช้สคริปต์ซึ่งระบุไลบรารีให้อยู่แล้ว

## Raspberry Pi gateway

[gateway/README.md](gateway/README.md) — สถานะของแต่ละโมดูลบน Pi, การติดตั้ง Mosquitto และเครื่องมือ legacy
