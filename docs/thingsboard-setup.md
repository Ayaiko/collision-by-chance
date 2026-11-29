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

## 4. Dashboard (ยังต้องสร้างใน UI)

ยังไม่มี dashboard JSON ใน repo — สร้างใน ThingsBoard UI โดยใช้ key เหล่านี้:
- `rover01`: `distance_mm`, `detected`, `roll_deg`, `pitch_deg`, `light_raw`, `actual_action`, `motor_enabled`, `connected`, `valid`, `simulated`
- `gateway01`: `temperature_c`, `pressure_hpa`, `label`, `confidence`, `fps`, `inference_ms`, `state`, `target_class`
- แสดงเวลาอัปเดตล่าสุดและแยกข้อมูล `simulated=true` ออกจากข้อมูลจริง

## 5. Pending
- รันกับบัญชีจริง (ยังไม่ได้รัน), ตรวจ quota/อัตราที่ plan อนุญาต
- service บน Pi ที่ต่อ bridge → EventMapper → CloudSync → sender (ยังไม่มี process หลัก)
- buffer แบบ durable บนดิสก์ และ dashboard JSON
