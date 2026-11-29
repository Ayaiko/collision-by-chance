# Autonomous Symbol Search Rover

รถหุ่นยนต์สี่ล้อที่สำรวจ **พื้นที่ในอาคารที่ไม่รู้จักและไม่มีโครงสร้าง** (สิ่งกีดขวางวางสุ่ม — ไม่ใช่เขาวงกต ไม่มีทางแยก/grid/เส้นทาง/marker ล่วงหน้า) เพื่อหาเป้าหมายที่เลือก — ผู้ใช้เลือกเป้าหมายด้วยรีโมต IR, รถสำรวจแบบ reactive (หยุด-scan-เลือกทิศ) และหลบสิ่งกีดขวาง, AI บน Raspberry Pi จำแนกสัญลักษณ์, รถหยุดเมื่อยืนยันว่าพบ และส่ง telemetry ขึ้น ThingsBoard
รายวิชา 2110575 IoT Systems and Digital Solutions, 2026/1

**แนวคิดหลัก:** การนำทางแบบ classical ตัดสินว่ารถไปทางไหนได้ ส่วน AI ขนาดเล็กตัดสินว่าสิ่งที่เห็นตรงกับเป้าหมายหรือไม่
เป้าหมาย PoC: `green_circle` · `red_triangle` · `blue_square` (OpenCV + CNN, + คลาส `unknown`) · `bottle` (pretrained detector — pending โมเดลจริง)

> **สถานะ:** สถาปัตยกรรมเป็น **แบบ PoC ที่เสนอ** ([docs/architecture.md](docs/architecture.md)) และสัญญา v1 ([docs/rover-v1-interfaces.md](docs/rover-v1-interfaces.md)) — มีโค้ดที่ไม่ขึ้นกับฮาร์ดแวร์พร้อม test แล้ว (serial codec Python/C++, serial bridge, Pi adapters + mock, mission state machine, MQTT mapping, cloud sync, node safety controller, ThingsBoard provisioning) ทดสอบส่วนควบคุมด้วย unit/mock/sim และทดสอบการตรวจป้ายจากไฟล์ภาพบน Raspberry Pi 5 จริงด้วย OpenCV และ MobileNetV2 ที่ฝึกไว้แล้ว — หลักฐานรายขั้นอยู่ใน [docs/rover-v1-progress.md](docs/rover-v1-progress.md)

## สถาปัตยกรรม

![System overview](docs/diagrams/system-overview.png)

- **ESP32 (Sensor Node, บนรถ):** VL53L0X, MPU6050, KY-018, KY-032 + ขับมอเตอร์ 4 ตัว + safety/watchdog ภายใน — safety ไม่ขึ้นกับ AI, MQTT หรือ Internet
- **Raspberry Pi (Gateway, บนรถ):** BMP280, KY-022, กล้อง CSI, OpenCV + CNN, mission manager/navigation, Mosquitto ในเครื่อง, cloud sync
- **ESP32 ↔ Pi:** USB Serial 115200 8N1, NDJSON v1 — schema [`shared/rover_v1/serial.schema.json`](shared/rover_v1/serial.schema.json), frame `hello`/`telemetry`/`status` (node) และ `arm`/`drive`/`stop` (Pi)
- **คำสั่งเคลื่อนที่:** mission manager → serial bridge แบบ in-process ทางเดียว — **ไม่มี MQTT/cloud command topic**
- **ThingsBoard Cloud:** เก็บ time-series และ dashboard — ไม่มีการสั่งมอเตอร์จาก cloud

| อุปกรณ์ | อยู่ที่ | Interface | MQTT topic |
|---|---|---|---|
| VL53L0X | ESP32 | I²C 0x29 | `rover/v1/node/distance` |
| MPU6050 | ESP32 | I²C 0x68/0x69 | `rover/v1/node/motion` |
| KY-018 | ESP32 | ADC | `rover/v1/node/light` |
| KY-032 | ESP32 | GPIO | `rover/v1/node/obstacle` |
| BMP280 | Pi | I²C 0x76/0x77 | `rover/v1/gateway/environment` |
| KY-022 | Pi | GPIO | `rover/v1/gateway/ir` |
| CSI camera | Pi | CSI | `rover/v1/ai/detection` |

### Data flow (MQTT ในรถ → Cloud)

![MQTT data flow](docs/diagrams/mqtt-data-flow.png)

### AI pipeline

คำสั่งตรวจป้ายจากรูปที่มีให้ พร้อมผลเปรียบเทียบ OpenCV และ MobileNetV2 บน Pi 5 อยู่ใน [รายงานการทดสอบภาพ](docs/vision-poc/README.md)

![AI pipeline](docs/diagrams/ai-pipeline.png)

### Navigation (reactive search, v1b)

state machine 15 states, stop-and-scan, weighted direction scoring, ประวัติการกระทำระยะสั้น, recovery และยืนยันเป้าหมายหลาย frame — ไม่มี DFS/SLAM; การหมุนบนรถจริงปิดอยู่จนกว่าจะ commission ([docs/navigation-v1.md](docs/navigation-v1.md))

benchmark **simulation** 36 seeds held-out (สนาม 3.2 × 2.4 m): พบเป้าหมาย 69 %, จบผิดเป้า 0 %, ชน 1 ครั้ง — ไม่ใช่ผลรถจริง

![Mission state machine (แบบเดิม)](docs/diagrams/mission-state-machine.png)

### Power

![Power architecture](docs/diagrams/power-architecture.png)

แผนภาพเต็มและ source อยู่ใน [docs/diagrams](docs/diagrams/README.md)

## เอกสาร

| เอกสาร | เนื้อหา |
|---|---|
| [docs/architecture.md](docs/architecture.md) | สถาปัตยกรรมฉบับเต็ม: ADR, hardware, การสื่อสาร, AI, navigation, rubric, acceptance tests |
| [docs/rover-v1-interfaces.md](docs/rover-v1-interfaces.md) | **สัญญา v1 ที่ใช้จริง**: interface ทุกโมดูล, serial v1, rover/v1 MQTT, work packages |
| [docs/rover-v1-progress.md](docs/rover-v1-progress.md) | หลักฐานการรันจริงของแต่ละ slice (คำสั่ง, exit code, pending) |
| [docs/thingsboard-setup.md](docs/thingsboard-setup.md) | ตั้งค่า device บน ThingsBoard ด้วยสคริปต์ (ผู้ใช้รันเอง) — device สร้างแล้วบน thingsboard.cloud |
| [AGENTS.md](AGENTS.md) / [CLAUDE.md](CLAUDE.md) | กติกาการพัฒนาสำหรับ agent (TDD, contract-first, ห้ามเปิดมอเตอร์) |
| [docs/serial-contract.md](docs/serial-contract.md), [docs/mqtt-contract.md](docs/mqtt-contract.md) | ร่างก่อนหน้า — **ถูกแทนที่ด้วยสัญญา v1** |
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
| `gateway/rover_v1/` serial_contract, serial_bridge, pi_adapters, mission, events, cloud_sync, model_manifest, thingsboard | tested (unit/mock/sim) — ยังไม่ต่อฮาร์ดแวร์/บริการจริง |
| `firmware/rover_v1/` wire codec + SafetyController (C++17) | tested (native C++ บน macOS) — **ยังไม่ cross-compile ESP32, ไม่มี HAL/GPIO/มอเตอร์** |
| Mosquitto adapter และ Pi GatewayService | ทดสอบกับ Mosquitto จริงและ ESP32 จำลอง ดู [คู่มือ Gateway](docs/gateway-v1.md) |
| [Rover Vision Lab](docs/vision-poc/README.md) | ทดสอบอัปโหลดภาพและกล้อง CSI สดพร้อมกรอบ OpenCV บน Pi 5 |
| Arduino HAL และ motor driver | **ยังไม่มี (pending)** |

## Rover v1 tests (ไม่ต้องมีฮาร์ดแวร์)

```bash
python3 -m venv .local/venv && .local/venv/bin/python -m pip install -r requirements-contracts.txt
```

```bash
.local/venv/bin/python scripts/check-rover-v1.py
```

```bash
.local/venv/bin/python scripts/benchmark-navigation.py
```

benchmark navigation แบบ seeded simulation (ผลเก็บใน [docs/rover-v1-navigation-benchmark.json](docs/rover-v1-navigation-benchmark.json))

รัน contract tests ของ v1 + legacy suites (sim/gesture/voice) + native C++ tests (codec, safety) — บน macOS ที่ SDK ใหม่กว่า linker ให้ตั้ง `SDKROOT` เป็น SDK ที่เข้ากันได้ (ดู [progress](docs/rover-v1-progress.md))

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
| 04_mpu6050_test | ความเร่ง m/s² และอัตราการหมุน rad/s | ใช้ต่อ (ESP32) — หน่วยตรงกับสัญญา v1 |
| 05_bmp280_test | ความดัน Pa และอุณหภูมิ °C | ตรวจโมดูลบนโต๊ะ — target อยู่ที่ Pi, สัญญาใหม่ใช้ hPa |
| 06_ky032_test | สถานะ OUT เมื่อทางโล่งและเมื่อมีวัตถุ | ใช้ต่อ (ESP32) |
| 07_ky018_test | ค่า ADC ดิบเมื่อบังและเปิดรับแสง | ใช้ต่อ (ESP32) |
| 08_ky022_test | เฟรม IR จากปุ่มรีโมต | อ่านรหัสรีโมตบนโต๊ะ — target อยู่ที่ Pi |
| 09_wifi_test | สถานะเชื่อมต่อ IP และ RSSI | legacy |
| 10_mqtt_test | heartbeat, telemetry ที่ระบุ validity และการตอบคำสั่งบนโต๊ะ | legacy ([สัญญาเดิม](docs/legacy/mqtt-wifi-bench.md)) |

สแกน I²C ตามด้วยทดสอบทีละเซนเซอร์หลังยืนยันว่าต่อสายแล้ว ([wiring](docs/wiring.md)) สำหรับ sketch เครือข่าย legacy ให้คัดลอก `libraries/RoverConfig/src/rover_secrets.example.h` เป็น `rover_secrets.h` ในโฟลเดอร์เดียวกัน แล้วกรอกข้อมูลเฉพาะเครื่อง (ไฟล์นี้อยู่นอก Git) ใน Arduino IDE ให้ติดตั้งไลบรารีท้องถิ่น RoverConfig ใต้ sketchbook/libraries หรือใช้สคริปต์ซึ่งระบุไลบรารีให้อยู่แล้ว

## Raspberry Pi gateway

[gateway/README.md](gateway/README.md) — สถานะของแต่ละโมดูลบน Pi, การติดตั้ง Mosquitto และเครื่องมือ legacy
