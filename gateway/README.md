# Raspberry Pi gateway (onboard)

ในสถาปัตยกรรมปัจจุบัน ([docs/architecture.md](../docs/architecture.md)) Raspberry Pi **ติดบนรถ** และรับผิดชอบเซนเซอร์ gateway 2 ตัว (BMP280, KY-022), กล้อง CSI, OpenCV + CNN, mission manager/navigation, Mosquitto ในเครื่อง, serial bridge ไป ESP32 และ cloud sync ไป ThingsBoard ส่วน ESP32 เป็นเจ้าของการขับมอเตอร์และ safety ภายใน

## สถานะของโค้ดในโฟลเดอร์นี้

| ส่วน | สถานะ | ความสัมพันธ์กับแบบใหม่ |
|---|---|---|
| `install-broker.py` | tested (Pi จริง + client จำลอง) | ใช้ต่อได้ แต่ต้องเปลี่ยนเป็น bind loopback และ ACL ตาม [mqtt-contract](../docs/mqtt-contract.md) |
| `roverctl.py` | tested (mock) — **legacy contract** | ใช้ [สัญญาเดิม](../docs/legacy/mqtt-wifi-bench.md) ที่ ESP32 ต่อ MQTT ตรง; ตรรกะ `auto-preview` ใช้อ้างอิงได้ |
| [`camera/record_wall.py`](camera/record_wall.py) | implemented (ไม่มีผลทดสอบบันทึกไว้) | ใช้อัดวิดีโอ CSI/USB เพื่อเก็บ dataset |
| [`sim/`](sim/README.md) | tested (sim + unit test) — legacy prototype | Manual/Auto หยุดหน้าอุปสรรค; ยังไม่มีภารกิจหาสัญลักษณ์ |
| [`gesture/`](gesture/README.md) | tested (sim) — **legacy, นอกขอบเขต** | สั่งด้วยท่ามือถูกตัดออก |
| [`voice/`](voice/README.md) | tested (sim) — **legacy, นอกขอบเขต** | สั่งด้วยเสียงถูกแทนที่ด้วยรีโมต IR |
| `serial_bridge/`, `sensors/`, `vision/`, `navigation/`, `cloud_sync/`, `mosquitto/` | **proposed — ยังไม่มี** | ดูโครงรีโปใน [architecture.md §8](../docs/architecture.md) |

## ติดตั้ง broker บน Pi (โค้ดปัจจุบัน)

ใช้กับ Mosquitto ติดตั้งใหม่บน Raspberry Pi OS / Debian 13 สคริปต์จะหยุดถ้าพบ broker config เดิมหรือบัญชี rover เดิม

```sh
sudo apt-get update
sudo apt-get install mosquitto python3-paho-mqtt
ip -br -4 addr
sudo python3 install-broker.py --user "$(id -un)" --lan-ip 172.20.10.4
```

สคริปต์นี้ทำตามแบบเดิม: Mosquitto ฟังที่ LAN IP กับ `127.0.0.1` เพื่อให้ ESP32 ต่อผ่าน Wi-Fi ได้ หาก DHCP เปลี่ยน IP ให้ปรับ listener ใน `/etc/mosquitto/conf.d/rover-gateway.conf` แล้ว restart Mosquitto
มีสองบัญชี MQTT แยกกัน สิทธิ์ฝั่ง Pi ส่ง command และอ่าน telemetry ส่วนฝั่ง C3 อ่าน command และส่ง telemetry บัญชีถูกสุ่มและเก็บที่ `~/.config/rover-gateway/` เก็บไฟล์ไว้นอก Git [Mosquitto authentication](https://www.mosquitto.org/documentation/authentication-methods/)

ในแบบใหม่ ESP32 ไม่ต่อ broker เอง (ใช้ USB Serial) จึงควรเปลี่ยนเป็นฟังเฉพาะ loopback และให้บัญชีแยกตามบริการบน Pi (serial bridge, sensors, vision, mission, cloud sync) — ยังไม่ได้ทำ

## [Legacy] สั่งและดูสถานะด้วย roverctl.py

ใช้กับ `tests/10_mqtt_test` และสัญญาเดิมเท่านั้น

```sh
python3 roverctl.py status
python3 roverctl.py ping
python3 roverctl.py stop
python3 roverctl.py intent left
python3 roverctl.py --timeout 30 auto-preview
```

- `ping` และ `stop` รอทั้งการรับจาก broker และคำตอบที่มี ID ตรงกันจากเฟิร์มแวร์ MQTT ข้อความ `ack_bench_only` คือผลทดสอบวงจรสื่อสาร
- `intent` รับ `forward`, `reverse`, `left`, `right` ส่งเหตุการณ์ตัวอย่างไปยัง `rover/preview/manual` แบบไม่ retain และมีอายุ 350 มิลลิวินาที (ไม่มีในแบบใหม่)
- `auto-preview` อ่านระยะจาก VL53L0X และสถานะวัตถุจาก KY-032 แล้วแสดง `STOP` หรือ `PATH_CLEAR` ใช้ `value` เป็นจำนวนเต็มบวกหน่วยมิลลิเมตรสำหรับ ToF และ Boolean `true` เมื่อเจอวัตถุสำหรับ KY-032 ทั้งคู่ต้องมี `valid: true`, มาจาก `node` และ `boot` เดียวกัน และได้รับใน 300 ms ล่าสุด ค่า 350 mm เป็นค่าเริ่มต้นสำหรับสาธิต สเก็ตช์ MQTT ปัจจุบันส่ง `valid: false` จึงควรเห็นสถานะหยุด

## [Legacy] แบบ Manual/Auto เดิม

แบบก่อนหน้ามีโหมด STOP / MANUAL (หน้าเว็บกดค้าง ส่งซ้ำ ~100 ms, หยุดเมื่อขาดคำสั่ง ~300 ms) / AUTO (วิ่งช้าแล้วหยุดหน้าอุปสรรค) และวาง KY-018 ไว้ที่ Pi ผ่าน ADC ภายนอก — **ถูกแทนที่แล้ว**:

- โหมดขับมือถูกแทนที่ด้วย mission state machine; แบบปัจจุบันคือ reactive search v1b (stop-and-scan, ไม่ใช่เขาวงกต) ดู [docs/navigation-v1.md](../docs/navigation-v1.md) และ [wiki/navigation.md](../wiki/navigation.md)
- KY-022 ใช้เลือกภารกิจ/START/STOP/RESET ไม่ใช่คำสั่งทิศทาง
- KY-018 อยู่ที่ ESP32 (ADR-08)

หลักการที่ยังใช้ต่อ: เริ่มที่ STOP เสมอ, ESP32 หยุดเองเมื่อขาดคำสั่งหรือค่า ToF/KY-032 ผิดปกติ, ลำดับสิทธิ์ = safety บนรถ > STOP จากผู้ใช้ > ภารกิจ > navigation, ห้ามอินทิเกรตความเร่งเป็นระยะทาง, ถอยอัตโนมัติต้องยืนยันพื้นที่ด้านหลัง, ระยะหยุดจริงต้องวัดจากระยะเบรกที่ความเร็วและพื้นผิวที่ใช้
