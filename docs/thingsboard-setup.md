# ThingsBoard Cloud setup (observation only)

> **สถานะ:** โค้ด provisioning และ sender มี unit test กับ HTTP จำลอง (`tests/contracts/test_thingsboard.py`) และ **ผู้ใช้รัน provisioning + smoke กับ thingsboard.cloud จริงแล้ว (2026-11-29)** — ยังไม่มีข้อมูลเซนเซอร์จริงและยังไม่มี dashboard

ผลรันจริงกับ `https://thingsboard.cloud` (2026-11-29, ผู้ใช้รันเองในเครื่อง macOS):
- `--dry-run`: key ผ่านการยืนยันตัวตน, `rover01` / `gateway01`: `would_create` — ไม่สร้างอะไร
- `--smoke`: `rover01` created (id `7aa10360-ebb0-11f1-9a44-493a121968cd`), `gateway01` created (id `7c1c58c0-ebb0-11f1-ab4e-dfd4fe9de952`); device token บันทึกที่ `~/.config/rover-gateway/thingsboard.json` (mode 600, นอก repo); API key ไม่ถูกเก็บ; smoke telemetry (`simulated: true`) — `accepted` ทั้งสอง device

## 1. สิ่งที่สคริปต์ทำ

`scripts/setup-thingsboard.py` (ใช้ `gateway/rover_v1/thingsboard.py`):

1. ตรวจ URL (บังคับ HTTPS ยกเว้น localhost)
2. ค้นหา device `rover01` และ `gateway01` ด้วย `GET /api/tenant/devices?deviceName=...` — ถ้าไม่มีให้สร้างด้วย `POST /api/device`
3. อ่าน access token ของแต่ละ device (`GET /api/device/{id}/credentials`, ต้องเป็นชนิด `ACCESS_TOKEN`)
4. บันทึก **device token** ลง `~/.config/rover-gateway/thingsboard.json` (mode 600, นอก repo — สคริปต์ปฏิเสธถ้า `--out` อยู่ใน repo)
5. `--smoke` (เลือกได้): ส่ง telemetry 1 จุดต่อ device ที่ติดป้าย `simulated=true`, `setup_check=true`

API key ของผู้ใช้ส่งใน header `X-Authorization: ApiKey <key>` (ThingsBoard ≥ 4.3) อ่านจาก `$TB_API_KEY` หรือ prompt แบบซ่อน **ไม่ถูกพิมพ์ ไม่ถูกเขียนลงไฟล์** และไม่จำเป็นหลังตั้งค่าเสร็จ — gateway ใช้ device token เท่านั้น

| Device | ข้อมูล | Topic ภายในที่ map มา |
|---|---|---|
| `rover01` | ข้อมูลจาก ESP32 ผ่าน serial bridge | `rover/v1/node/*`, `rover/v1/control/status`, `rover/v1/device/heartbeat` |
| `gateway01` | เซนเซอร์ Pi + AI + mission | `rover/v1/gateway/*`, `rover/v1/ai/detection`, `rover/v1/mission/status` |

## 2. ขั้นตอน (ผู้ใช้รันเอง)

```bash
python3 scripts/setup-thingsboard.py --url https://thingsboard.cloud --dry-run
```

```bash
python3 scripts/setup-thingsboard.py --url https://thingsboard.cloud --smoke
```

เปลี่ยน URL ให้ตรงกับ instance ที่ใช้จริง (เช่น `https://eu.thingsboard.cloud` หรือ server ของคณะ) แล้ว **revoke API key** ใน ThingsBoard (Profile → API keys) เมื่อเสร็จ

## 3. การส่งข้อมูลจริง

`CloudSync(ThingsBoardHttpSender(url, tokens), clock)` ส่งเป็น batch ไปที่ `POST /api/v1/<device-token>/telemetry` โดยใช้ timestamp เดิมของข้อมูล (`[{"ts": ..., "values": {...}}]`), downsample telemetry ปกติ (~5 s), event ส่งทันที, backoff เมื่อเครือข่ายล้ม, **ไม่มี RPC/คำสั่งจาก cloud**
โหลด token: `url, tokens = load_credentials()` (จาก `gateway/rover_v1/thingsboard.py`)

## 4. Dashboard

ไฟล์: [`shared/rover_v1/thingsboard/rover-dashboard.json`](../shared/rover_v1/thingsboard/rover-dashboard.json) สร้างจาก `gateway/rover_v1/tb_dashboard.py` (test: `tests/contracts/test_tb_dashboard.py`) — **ยังไม่เคย import เข้า ThingsBoard จริง**

สร้างได้ 2 ทาง (เลือกทางเดียว):

```bash
python3 scripts/setup-thingsboard.py --url https://thingsboard.cloud --dashboard --dry-run
python3 scripts/setup-thingsboard.py --url https://thingsboard.cloud --dashboard
```

หรือใน UI: **Dashboards → + → Import dashboard** แล้วเลือกไฟล์ JSON ข้างบน (ไม่ต้องใช้ API key)

`--dashboard` สร้าง dashboard ชื่อ `Rover v1 - observation` ถ้ายังไม่มีชื่อนี้ — **ไม่เขียนทับ**ของเดิม (ถ้าต้องการสร้างใหม่ ให้ลบใน UI ก่อน) และไม่แตะ device/token

| แถว | widget | device | key |
|---|---|---|---|
| 1 | ค่าล่าสุด (entities table) | `rover01` | `distance_mm`, `detected`, `roll_deg`, `pitch_deg`, `light_raw`, `actual_action`, `motor_enabled`, `connected`, `distance_valid`, `motion_valid`, `obstacle_valid`, `simulated` |
| 1 | ค่าล่าสุด (entities table) | `gateway01` | `state`, `target_class`, `label`, `confidence`, `fps`, `temperature_c`, `pressure_hpa`, `environment_valid`, `detection_valid`, `simulated` |
| 2 | กราฟ 15 นาที | `rover01` | `distance_mm`; `roll_deg` + `pitch_deg` |
| 3 | กราฟ 15 นาที | ทั้งคู่ | `light_raw`; `temperature_c`; `pressure_hpa` |
| 4 | กราฟ 15 นาที | `gateway01` | `confidence` + `fps`; `inference_ms` |
| 5 | ตารางประวัติ 24 ชม. | `gateway01` / `rover01` | mission/detection (`state`, `target_class`, `reason`, `label`, `confidence`) / motor-link (`actual_action`, `motor_enabled`, `accepted`, `status_reason`, `connected`) |

หลักการ:
- เลือก device ด้วย **device type** (`rover-node`, `rover-gateway`) → ไฟล์ไม่มี id ของ tenant หรือ token
- ไม่มี widget ควบคุม/RPC (observation only, ADR-07) — test ตรวจ
- ค่า `simulated=true` ถูกไฮไลต์สีส้มในตารางค่าล่าสุด
- รูปแบบ widget (`system.time_series_chart`, `system.cards.entities_table`, `system.cards.timeseries_table`) ยึดตาม demo dashboard ของ ThingsBoard v4.4.1 (Apache-2.0)
- key มาจาก `gateway/rover_v1/cloud_map.py`: field ที่ชนกันใน device เดียว (`valid`, `reason`, `sample_ms`) เติม prefix ตาม topic เช่น `distance_valid`, `status_reason` (ปิด open-question #23)
- **dashboard ที่สร้างบนบัญชีแล้ว (2026-11-29) เป็นเวอร์ชันก่อนเพิ่มคอลัมน์ validity** — ลบใน UI แล้วรัน `--dashboard` ใหม่ถ้าต้องการเวอร์ชันนี้ (สคริปต์ไม่เขียนทับ)

## 5. Pending
- ~~รันกับบัญชีจริง~~ (ทำแล้ว 2026-11-29), ตรวจ quota/อัตราที่ plan อนุญาต
- service บน Pi ที่ต่อ bridge → EventMapper → CloudSync → sender (ยังไม่มี process หลัก)
- buffer แบบ durable บนดิสก์
- import dashboard เข้าบัญชีจริงและตรวจว่า widget แสดงผลถูก (ตอนนี้ตรวจแค่โครงสร้างด้วย unit test)
