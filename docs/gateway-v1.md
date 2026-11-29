# Pi gateway v1: serial → MQTT → ThingsBoard

> **สถานะ (2026-11-29):** software ครบตามสัญญา v1 §4 และทดสอบแล้วระดับ unit + **software integration กับ Mosquitto 2.1.4 จริง + paho-mqtt 2.1.0 จริง + ESP32 จำลอง** (`tests/contracts/test_mqtt_e2e.py`) — **ยังไม่เคยรันบน Raspberry Pi, ยังไม่ต่อ ESP32 จริง, ยังไม่ส่งข้อมูลเซนเซอร์จริงถึง ThingsBoard**

## โมดูล

| ไฟล์ | หน้าที่ |
|---|---|
| `gateway/rover_v1/mqtt_adapter.py` | `MqttEventBus` (paho): publish อย่างเดียว ไม่ subscribe, broker ต้องเป็น loopback (เว้นแต่ `allow_remote`), QoS 0 ทิ้งตอน offline, QoS 1 เข้าคิวจำกัดของ paho, ไม่ retain, error นับใน `stats` ไม่ throw เข้า loop |
| `gateway/rover_v1/broker_config.py` + `scripts/setup-mosquitto-v1.py` | สร้าง conf (listener `127.0.0.1` เท่านั้น, `allow_anonymous false`), ACL จาก `mqtt-topics.json`, password file (hash ด้วย `mosquitto_passwd -U`), profile ของ client (mode 600) — ไม่เขียนทับ, ปฏิเสธถ้ามี config legacy ค้างอยู่ |
| `gateway/rover_v1/cloud_map.py` | MQTT payload → key ของ ThingsBoard ต่อ device; field ที่ชนกันใน device เดียวเติม prefix ตาม topic (`distance_valid`, `status_reason`) |
| `gateway/rover_v1/cloud_sync.py` | คิวจำกัดเดิม + lock: ส่ง HTTP **นอก lock** และ `BackgroundFlusher` ส่งใน thread แยก → เครือข่ายช้าไม่บล็อก serial loop |
| `gateway/rover_v1/service.py` | `GatewayService.tick()`: bridge → MQTT + cloud, IR (select/start/stop/reset), BMP280, กล้อง + detector, mission → `CommandOwner` |
| `gateway/rover_v1/runner.py` + `scripts/run-gateway-v1.py` | เปิดซิมนำทาง `--simulate`, ซิมทดสอบ gateway `--simulate --sim-gateway` หรือ live |
| `gateway/rover_v1/sim_node.py` | ESP32 จำลองบน SerialTransport ตัดสินคำสั่งด้วย `safety_reference.Gate` (oracle ไม่ใช่ firmware) — ใช้ในเทสต์/E2E เท่านั้น |

## กติกาความปลอดภัยที่โค้ดบังคับ (มีเทสต์)

- ไม่มีเส้นทางคำสั่งมอเตอร์ทาง MQTT/cloud: gateway ไม่ subscribe, ACL ไม่มี topic `command`, ผู้สังเกต (observer) อ่านได้อย่างเดียว
- `allow_motion` ปิดเป็นค่าเริ่มต้น → ส่งได้แค่ STOP; **โหมด live ปฏิเสธ `allow_motion`** ใน slice นี้ (ต้องมีการอนุญาตจาก operator + ผลทดสอบยกล้อ)
- โหมด live ปฏิเสธ component ที่ติดป้าย `simulated` และโหมด gateway จำลองรับเฉพาะ serial transport ที่ติดป้าย `simulated`
- ก่อนตัดสินใจจะตรวจอายุ telemetry อีกครั้งด้วยนาฬิกา Pi ถ้าเก่ากว่า 300 ms หรือ link หลุด ระบบส่ง STOP และรายงาน FAULT
- ถ้ากล้องหรือตัวตรวจจับทำงานผิดพลาดระหว่างภารกิจ ระบบส่ง STOP และรายงาน FAULT
- กด STOP ที่รีโมต → ส่ง `stop` ถึง node ทันทีแม้ปิด motion อยู่; ปิดโปรแกรม → ส่ง STOP และ publish status สุดท้าย

## ใช้งาน

เตรียม Python สำหรับซิมและรันตัวนำทาง `ReactiveNavigationMission` จาก root ของรีโป

```bash
python3 -m venv .local/venv
.local/venv/bin/python -m pip install -r requirements-contracts.txt
.local/venv/bin/python scripts/run-gateway-v1.py --simulate
```

ฉากเริ่มต้นมีสิ่งกีดขวางด้านหน้าและเป้า `blue_square` อีกด้าน เปลี่ยนเป้าด้วย `--sim-target` ได้ รวมถึง `bottle` เวลาผ่านในซิมทีละ 100 ms โดยค่าเริ่มต้น กำหนดเวลาสูงสุดด้วย `--seconds` ได้ ผล JSON ระบุ `simulated: true` เส้นทางกับพิกัดสนามเป็นมิลลิเมตร และการเปลี่ยนสถานะใช้เวลาเสมือนเป็นมิลลิวินาที `success` นับเฉพาะเป้าที่ซิมยืนยันว่าถูกจริงครบทุกเฟรมที่ใช้ยืนยัน

เพิ่ม `--sim-scenario comm_loss --sim-seed 100` เพื่อจำลอง link หลุด หรือ `--sim-scenario camera_error` เพื่อจำลองกล้องเสีย ฉากที่เลือกด้วย `--sim-scenario` ใช้สนาม 3.2 × 2.4 เมตรและ seed 100 เป็นค่าเริ่มต้น

ใช้ `--sim-gateway --reactive` เพื่อทดสอบ mission ใหม่ผ่าน GatewayService และ ESP32 จำลอง ตัวเลือก `--allow-motion` ให้ส่งคำสั่งผ่าน gate จำลองซึ่งรองรับเดินหน้าและหยุด

```bash
.local/venv/bin/python scripts/run-gateway-v1.py --simulate --sim-gateway --reactive --no-mqtt --no-cloud --sim-target green_circle --allow-motion --seconds 15
```

สำหรับเก็บค่าเซนเซอร์และทดสอบ navigation บน Pi แบบอ่านอย่างเดียว ใช้ `--live-observe` ตาม [ขั้นตอนคาลิเบรตรถขับสองล้อ](navigation-calibration-2wd.md)

การทดสอบ Gateway ที่ต่อ MQTT จาก Pi ต้องใช้ ESP32 ที่รัน firmware serial v1 โหมด Gateway ส่งคำสั่ง STOP ได้

```bash
sudo python3 scripts/setup-mosquitto-v1.py --user <pi-user> --dry-run
sudo python3 scripts/setup-mosquitto-v1.py --user <pi-user>
sudo systemctl restart mosquitto
python3 scripts/run-gateway-v1.py --serial-port /dev/serial/by-id/<esp32>
```

ต้องติดตั้ง `paho-mqtt==2.1.0` และ `pyserial` บน Pi; ถ้ามี config Wi-Fi bench เดิม (`/etc/mosquitto/conf.d/rover-gateway.conf`) ต้องเอาออกก่อน เพราะใช้พอร์ต 1883 เหมือนกัน

## ยังไม่มี (pending)

- การต่อ BMP280, KY-022, Picamera2 และ detector เข้ากับ live Gateway ภารกิจจากรีโมตบนรถจริงยังรอการต่ออุปกรณ์
- คิว cloud แบบ durable บนดิสก์ (ตอนนี้อยู่ในหน่วยความจำ จำกัดจำนวน/ไบต์)
- systemd unit, การทดสอบบน Pi, E2E กับ ESP32 จริง, ทดสอบ reconnect เมื่อ broker restart บน Pi
