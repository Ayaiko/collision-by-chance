# แก้ปัญหาแบบตรวจทีละจุด

- **redefinition of setup/loop** เครื่องมือ Arduino นำไฟล์ .ino ที่อยู่ในโฟลเดอร์ sketch เดียวกันมารวมก่อนคอมไพล์ จากข้อความ error ที่ให้มา lab4.ino และ 1234.ino มีนิยามชื่อซ้ำ บน Windows ให้ดูรายชื่อและเลขบรรทัดจาก Verify-Windows.ps1 เก็บแล็บเดิมไว้ แล้วเปิดไฟล์ .ino จากโฟลเดอร์การทดสอบที่ตรงชื่อ [Arduino sketch build process](https://docs.arduino.cc/arduino-cli/sketch-build-process/)
- **IDE กำลังอัปเดต** รอให้จบก่อนปิด IDE แล้วรันสคริปต์อีกรอบ สคริปต์ใช้ CLI ที่มีอยู่ก่อนและติดตั้งเฉพาะสิ่งที่ขาด
- **ไม่มี COM** เปรียบเทียบรายการ USB และ Ports ของ Windows ก่อนและหลังเสียบบอร์ดโดยตรง ทดลองสาย data และพอร์ตอื่น ถ้ามี USB bridge ให้ตรวจ VID/PID กับชิปบนบอร์ดก่อนเลือกไดรเวอร์และหมายเลขพอร์ต
- **Access denied / port busy** ปิด Serial Monitor, Serial Plotter และโปรแกรมที่จับ COM แล้วลองอีกครั้ง
- **esptool รอเชื่อมต่อ** หากบอร์ดมีปุ่ม BOOT และ RESET ให้กด BOOT ค้าง กด RESET หนึ่งครั้งแล้วปล่อย RESET จากนั้นปล่อย BOOT หลังเข้าสู่ download mode ตรวจ COM ใหม่แล้วรัน -VerifySerial หากพอร์ตของแอปไม่กลับมาหลังแฟลช ให้กด RESET หนึ่งครั้งโดยปล่อย BOOT ไว้
- **อัปโหลดผ่านแต่ข้อความไม่ขึ้น** ตรวจ USB CDC On Boot = Enabled, baud = 115200, COM หลัง re-enumerate และเปิด DTR สคริปต์เก็บ output จริงไว้ให้แยกกรณีสาย/พอร์ต/เฟิร์มแวร์ ถ้าใช้ bridge ภายนอกบอร์ดที่ต่อ UART แยก ต้องอ่านช่องที่ firmware Serial แมปไปจริง
- **I²C ไม่พบอุปกรณ์** ตรวจ GND, ป้าย SDA/SCL, แรงดัน pull-up และที่อยู่สลับของ MPU6050/BMP280 ลดเหลือหนึ่งโมดูลแล้วสแกนที่ 100 kHz ค่า ACK แสดงว่ามีอุปกรณ์ตอบที่อยู่นั้น การยืนยันชนิดต้องรันไดรเวอร์และสังเกตว่าค่าเปลี่ยนตามการทดลอง
- **ไม่เห็นพอร์ต serial บน Pi** ดู `ls -l /dev/serial/by-id/` ก่อน แล้วจึง `/dev/ttyUSB*` หรือ `/dev/ttyACM*` ตามชนิด USB ของบอร์ด (USB-UART bridge หรือ native USB CDC) ผู้ใช้ต้องอยู่กลุ่ม `dialout` และต้องมีโปรแกรมเดียวที่เปิดพอร์ต (serial bridge) — ปิด Serial Monitor/`screen` ก่อน ดู [serial-contract](serial-contract.md)
- **กล้อง CSI ไม่ขึ้น** ปิดไฟก่อนเสียบสายแพ ตรวจทิศของสายแพและ connector ให้ตรงรุ่น Pi แล้วลอง `rpicam-hello --list-cameras`
- **[Legacy] MQTT ไม่ online** (เฉพาะ `09_wifi_test`/`10_mqtt_test` ที่ ESP32 ต่อ Wi-Fi ตรง) ตรวจ IP/ชื่อโฮสต์ของ Raspberry Pi, listener และบัญชี Mosquitto, Wi-Fi 2.4 GHz, ACL ทั้ง publish/subscribe และเวลา NTP ก่อนส่งคำสั่งที่มีวันหมดอายุ

[ขั้นตอนติดตั้ง ESP32 Core ของ Espressif](https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html)
