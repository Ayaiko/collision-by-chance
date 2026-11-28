# ผลตรวจ ESP32-C3 สำหรับ rover

> **บันทึกประวัติ (verified history) — ไม่แก้ผลเดิม.** ผลในหน้านี้ได้ก่อนสถาปัตยกรรม Autonomous Symbol Search Rover ([architecture.md](architecture.md))
> - คอมไพล์ sketch 01–08 ยังใช้เป็น bench test ได้ (ถ้าใช้ ESP32-C3 SuperMini); 09 Wi-Fi และ 10 MQTT เป็น legacy เพราะแบบใหม่ใช้ USB Serial
> - ผลทดสอบ Pi gateway ด้านล่างเป็นการทดสอบกับ client ESP32 **จำลอง** ตาม [สัญญา MQTT เดิม](legacy/mqtt-wifi-bench.md) ไม่ใช่ผลจากบอร์ดจริง
> - ยังไม่มีผลจากเซนเซอร์จริง มอเตอร์ serial bridge กล้อง AI หรือ ThingsBoard

## ขอบเขตเครื่องที่ตรวจ

โฮสต์ที่เข้าถึงในแชตเป็น macOS 26.6 arm64 (Darwin 25.6.0) ผู้ใช้ยืนยันว่ายังไม่ได้เสียบบอร์ด Arduino CLI board list รายงานเฉพาะ /dev/cu.Bluetooth-Incoming-Port และ /dev/cu.debug-console โดยไม่มีบอร์ดที่จับคู่ได้ ไม่พบ Arduino IDE, Arduino CLI หรือ ESP32 core เดิมใน PATH และตำแหน่ง Arduino มาตรฐานบน Mac จึงใช้ Arduino CLI และ sketchbook ชั่วคราวแยกสำหรับ cross-compile

เครื่อง Windows และไดรฟ์ C: ยังเข้าถึงไม่ได้ในเซสชันนี้ จึงยังไม่มี Windows version, ข้อมูลการติดตั้ง IDE บน Windows, VID/PID ของบอร์ด, รุ่นชิปจริง หรือหมายเลข COM ที่ยืนยันได้ รายการบน Mac และผลการคอมไพล์สำหรับชิปเป้าหมายใช้แทนการตรวจ USB บน Windows ไม่ได้

จาก compiler diagnostic ที่ผู้ใช้ให้มา ทั้ง lab4.ino และ 1234.ino นิยาม setup และ loop ใน sketch folder เดียวกัน จึงซ้ำเมื่อ Arduino รวมไฟล์ ยังไม่ได้เปิดไฟล์ต้นฉบับบน Windows และไม่มีการเปลี่ยนไฟล์แล็บเดิม สคริปต์ Windows จะสแกนรายชื่อและเลขบรรทัดจริงแบบอ่านอย่างเดียว โปรเจกต์ใหม่มีสเก็ตช์อิสระสิบโฟลเดอร์ ตรวจแล้วว่าแต่ละโฟลเดอร์มี setup และ loop อย่างละหนึ่งนิยาม

## ฮาร์ดแวร์และเครือข่าย

| ขั้น | ผล |
|---|---|
| ตรวจรุ่นบอร์ดและพอร์ตจริง | รอเชื่อมต่อบอร์ด |
| อัปโหลด 01_serial_test | ยังไม่ได้ทดสอบ |
| อ่าน Serial ที่ 115200 ประมาณ 10 วินาที | ยังไม่ได้ทดสอบ จึงไม่มีข้อความที่จับได้จริง |
| อัปโหลด I²C scanner | รอยืนยันการต่อเซนเซอร์หลังทดสอบ serial |
| ยืนยันค่าจริงของ VL53L0X, MPU6050, BMP280, KY-032, KY-018, KY-022 | ยังไม่ได้ทดสอบ |
| Wi-Fi และ Mosquitto บน Pi | ยังไม่ได้ทดสอบกับเครือข่ายจริง |
| มอเตอร์ | ไม่ได้จ่ายไฟหรือเขียนขาควบคุม |

ขั้นถัดไปทางกายภาพคือเสียบ C3 ด้วย USB data cable เพียงเส้นเดียว ปิด Serial Monitor แล้วรัน Verify-Windows.ps1 -VerifySerial ผลจะบันทึกรายเครื่องที่ .local/windows-*.txt และ serial-capture.txt เมื่อ serial ผ่านแล้วจึงถอด USB และเตรียมต่อ VL53L0X ตาม wiring.md

## ผล cross-compile บน Mac

Arduino CLI 1.6.0, Espressif ESP32 Arduino Core 4.0.0, esptool 5.3.1 ใช้ board definition ESP32C3 Dev Module โดยมี FQBN `esp32:esp32:esp32c3:CDCOnBoot=cdc,UploadSpeed=115200` ตรวจค่า build.mcu=esp32c3, build.cdc_on_boot=1 และ upload.speed=115200 จาก CLI แล้ว Wireless tests คอมไพล์ด้วย config ว่าง

| Sketch | ผลคอมไพล์ | ขนาด app .bin (ไบต์) | SHA-256 (12 ตัวแรก) |
|---|---|---:|---|
| 01_serial_test | ผ่าน | 308,944 | dc9e68968f0a |
| 02_i2c_scanner | ผ่าน | 328,112 | a232a406abed |
| 03_vl53l0x_test | ผ่าน | 342,544 | d5c7e4d820ea |
| 04_mpu6050_test | ผ่าน | 335,600 | d4039af7c6c6 |
| 05_bmp280_test | ผ่าน | 336,560 | 4fad40f6a89b |
| 06_ky032_test | ผ่าน | 309,152 | 55645f3f58a4 |
| 07_ky018_test | ผ่าน | 316,128 | 6cbc86caf82b |
| 08_ky022_test | ผ่าน | 326,992 | e4e996a13d4f |
| 09_wifi_test | ผ่าน | 1,005,696 | 2ee8c0c43e04 |
| 10_mqtt_test | ผ่าน | 1,021,344 | 85b3299ec295 |

ตรวจ header ของไบนารีทั้งสิบพบ chip ID 5 และใช้ esptool image-info ตรวจ serial firmware อีกครั้ง ได้ Detected image type: ESP32-C3 บันทึกนี้ใช้ยืนยัน build target เท่านั้น

## ไลบรารีใน sketchbook ที่ใช้คอมไพล์

| ชื่อใน Library Manager | เวอร์ชันจาก lib list | การใช้งาน |
|---|---:|---|
| Adafruit BMP280 Library | 3.0.0 | ตามโจทย์ |
| Adafruit BusIO | 1.17.4 | ตามโจทย์ |
| Adafruit GFX Library | 2.0.0 | dependency ที่ Library Manager ติดตั้ง |
| Adafruit MPU6050 | 2.2.9 | ตามโจทย์ |
| Adafruit SSD1306 | 2.5.17 | dependency ที่ Library Manager ติดตั้ง |
| Adafruit Unified Sensor | 1.1.15 | ตามโจทย์ |
| Adafruit_VL53L0X | 1.2.5 | ตามโจทย์ |
| ArduinoJson | 7.4.3 | ตามโจทย์ |
| IRremote | 4.7.1 | ตามโจทย์ |
| PubSubClient | 2.8 | ตามโจทย์ |

Wire และ WiFi มาพร้อม ESP32 Core 4.0.0 ส่วน RoverConfig 1.0.0 เป็นไลบรารีภายในโปรเจกต์ สคริปต์ Verify-Windows.ps1 ผ่านการตรวจ grammar ของ PowerShell แบบ static การรันบน Windows จริงยังรอเข้าถึงเครื่องและบอร์ด

## ทดสอบ Pi gateway

ทดสอบบน Raspberry Pi ที่ใช้ Debian 13 arm64, Mosquitto 2.0.21 และ Paho 2.1.0 ใช้ broker ที่ติดตั้งจริงกับ MQTT client จำลองฝั่ง ESP32

| การทดสอบ | ผล |
|---|---|
| `ping` และ `stop` | Pi ได้ `ack_bench_only` พร้อม ID ตรงกับคำสั่งทั้งสอง |
| `intent left` | ได้ข้อความบน preview topic อายุ 350 ms แบบไม่ retain |
| สิทธิ์ Pi กับ ESP32 | Broker ปฏิเสธการเขียน telemetry โดยใช้บัญชี Pi |
| `auto-preview` | แสดงทางโล่งเมื่อได้ข้อมูลจำลองทั้งสองตัว และแสดงหยุดเมื่อ IR เจอวัตถุ ToF ใกล้เกณฑ์ ข้อมูลผิด หรือข้อมูลหมดอายุ |
| ออกจาก broker ของตัวรับจำลองแล้วส่ง `ping` | CLI แจ้งว่าไม่มีคำตอบและคืน exit code 2 |

การทดสอบ MQTT บน Pi ยังรอ ESP32-C3 ที่แฟลชเฟิร์มแวร์แล้ว เซนเซอร์และมอเตอร์จริงยังอยู่ในขั้นเตรียมทดสอบ
