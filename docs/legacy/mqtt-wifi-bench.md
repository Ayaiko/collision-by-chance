# [Legacy] MQTT บน LAN สำหรับชุดทดสอบ

> **LEGACY — ถูกแทนที่แล้ว (2026-11-29).** สัญญานี้ใช้กับแบบเดิมที่ ESP32-C3 ต่อ Wi-Fi และ MQTT ตรงถึง Mosquitto บน Pi
> สถาปัตยกรรมปัจจุบันใช้ USB Serial ระหว่าง ESP32 กับ Pi ([serial-contract](../serial-contract.md)) และสัญญา MQTT ใหม่ ([mqtt-contract](../mqtt-contract.md))
> เก็บไว้เพราะ `tests/10_mqtt_test` และ `gateway/roverctl.py` ยังใช้สัญญานี้ และผลทดสอบ mock บน Pi ใน [environment-report](../environment-report.md) อ้างอิงสัญญานี้


ESP32-C3 ติดต่อ Mosquitto บน Raspberry Pi โดยใช้บัญชี LAN จากไฟล์ secrets ฝั่ง gateway เป็นผู้ซิงก์ขึ้น ThingsBoard คอนฟิกเริ่มต้นใช้ TCP port 1883 บนเครือข่ายทดสอบที่เชื่อถือได้ ข้อมูล login แบบนี้เดินทางเป็น plaintext บน LAN

| Topic | ทิศทาง | Payload / ความหมาย |
|---|---|---|
| rover/node/distance | C3 → Pi | ช่องสำหรับ VL53L0X |
| rover/node/motion | C3 → Pi | ช่องสำหรับ MPU6050 |
| rover/node/environment | C3 → Pi | ช่องสำหรับ BMP280 |
| rover/node/obstacle | C3 → Pi | ช่องสำหรับ KY-032 |
| rover/device/heartbeat | C3 → Pi | connected, rssi_dbm, motor_enabled |
| rover/control/command | Pi → C3 | id, action, issued_at, expires_at |
| rover/control/status | C3 → Pi | connection หรือผลตรวจคำสั่งพร้อม command_id เมื่ออ่านได้ |

ชุดทดสอบเครือข่ายส่ง heartbeat และตัวอย่างทั้งสี่ช่องทุก 5 วินาที โดยใส่ `valid=false`, `value=null` และเหตุผล `sensor_not_sampled_in_network_test` ทุกครั้ง โปรแกรมฝั่งรับควรเว้นการเก็บ value เป็นค่าที่วัดจริง ส่วนเวลาได้รับยังบันทึกได้ แต่ละข้อความที่โปรแกรมส่งมี node, boot, seq และ uptime_ms โดย seq เพิ่มต่อการพยายามส่งแต่ละครั้ง ใช้ (node, boot, seq) เมื่อวิเคราะห์ข้อความซ้ำ ช่องว่างในลำดับอาจเกิดขึ้นเมื่อส่งไม่สำเร็จ

สถานะ connected เป็น retained และ broker มี retained Last Will สำหรับ disconnected ซึ่งเตรียมไว้ล่วงหน้าด้วย node และ boot ข้อความตอบคำสั่งและข้อมูลรายคาบเป็น non-retained ฝั่งส่งคำสั่งควรตั้ง retain=false ใช้ QoS 1 ได้ ฝั่ง ESP32 ส่ง telemetry แบบ QoS 0 คำสั่ง bench เป็น idempotent เมื่อ broker ส่งซ้ำอาจได้ ACK ซ้ำ

คำสั่งใช้ Unix epoch UTC เป็นวินาที ตัวอย่างต่อไปนี้ให้สร้างเวลา ณ ตอนส่งบน Pi แล้วส่งค่า JSON ที่พิมพ์ไปยัง rover/control/command ด้วยบัญชี LAN ของทีม

```sh
python3 -c 'import json,time,uuid; t=int(time.time()); print(json.dumps(dict(id=str(uuid.uuid4()),action="ping",issued_at=t,expires_at=t+10)))'
```

คำสั่งจะผ่านได้เมื่อบอร์ดมีเวลาอ้างอิงที่ใช้ได้ และ issued_at ≤ เวลาปัจจุบัน < expires_at โดยหน้าต่างอายุไม่เกิน 60 วินาที ผลตอบกลับมี ack_bench_only, malformed, clock_unavailable, expired, invalid_window หรือ unsupported ชุดนี้ยอมรับ ping และ stop เพื่อทดสอบสัญญาเท่านั้น motor_enabled เป็น false ตลอด และทุก sketch ไม่มี output pin สำหรับมอเตอร์

เครือข่าย Wi-Fi ลองเชื่อมใหม่ตามเวลาทุก 15 วินาที MQTT มี worker แยก ดูแล socket ทั้งหมด ลองใหม่ทุก 5 วินาทีโดยไม่ขวาง Arduino loop แล้ว subscribe ใหม่หลังเชื่อมสำเร็จ
