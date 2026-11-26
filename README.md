# Rover hardware bench

ชุดทดสอบ ESP32-C3 SuperMini สำหรับรถสำรวจ ใช้ USB CDC ที่ 115200 baud แต่ละโฟลเดอร์ใน `tests/` เป็น Arduino sketch อิสระ บอร์ด ESP32 อ่านเซนเซอร์และคุยกับ Mosquitto บน Raspberry Pi ส่วนการซิงก์ ThingsBoard เป็นงานฝั่ง gateway

## เริ่มบน Windows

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

## สิ่งที่แต่ละ sketch ทดสอบ

| Sketch | สังเกตผลบน Serial |
|---|---|
| 01_serial_test | ข้อความซ้ำทุกวินาที |
| 02_i2c_scanner | ที่อยู่ที่ตอบ ACK และจำนวน bus errors |
| 03_vl53l0x_test | ระยะมิลลิเมตรและ validity ของตัวอย่าง |
| 04_mpu6050_test | ความเร่ง m/s² และอัตราการหมุน rad/s |
| 05_bmp280_test | ความดัน Pa และอุณหภูมิ °C |
| 06_ky032_test | สถานะ OUT เมื่อทางโล่งและเมื่อมีวัตถุ |
| 07_ky018_test | ค่า ADC ดิบเมื่อบังและเปิดรับแสง |
| 08_ky022_test | เฟรม IR จากปุ่มรีโมต |
| 09_wifi_test | สถานะเชื่อมต่อ IP และ RSSI |
| 10_mqtt_test | heartbeat, telemetry ที่ระบุ validity และการตอบคำสั่งบนโต๊ะ |

สแกน I²C ตามด้วยทดสอบทีละเซนเซอร์หลังผู้ใช้ยืนยันว่าต่อสายแล้ว สำหรับเครือข่าย ให้คัดลอก `libraries/RoverConfig/src/rover_secrets.example.h` เป็น `rover_secrets.h` ในโฟลเดอร์เดียวกัน แล้วกรอกข้อมูล Wi-Fi, Mosquitto ของ Pi และ time server เฉพาะเครื่อง ไฟล์ตัวอย่างตั้งข้อมูลเครือข่ายเป็นค่าว่างและยังคอมไพล์ได้ ใน Arduino IDE ให้ติดตั้งไลบรารีท้องถิ่น RoverConfig ใต้ sketchbook/libraries หรือใช้สคริปต์ซึ่งระบุไลบรารีให้อยู่แล้ว

[ผลการตรวจและคอมไพล์](docs/environment-report.md) · [การต่อสาย](docs/wiring.md) · [แก้ปัญหา](docs/troubleshooting.md) · [MQTT](docs/mqtt-contract.md)

## Raspberry Pi gateway

ฝั่ง Pi มีสคริปต์ตั้ง Mosquitto พร้อมบัญชีแยกตามหน้าที่ คำสั่งทดสอบ `ping`/`stop` และตัวดูผลกฎ ToF กับ IR จากข้อมูล MQTT [ตั้งค่า gateway และดูแบบ Manual/Auto](gateway/README.md)
