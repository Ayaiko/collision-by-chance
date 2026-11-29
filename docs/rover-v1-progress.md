# Rover v1 — implementation progress and evidence

ไฟล์นี้บันทึกหลักฐานการรันจริงของแต่ละ slice ตาม [rover-v1-interfaces.md §6](rover-v1-interfaces.md) — คำสั่ง, exit code, จำนวน test และสิ่งที่ยังไม่ได้ตรวจ
ห้ามเขียนว่าผ่านโดยไม่มีผลรันประกอบ ผลจาก mock/sim **ไม่ใช่**หลักฐานฮาร์ดแวร์

Branch: `feat/rover-v1-contracts` (แตกจาก `docs/symbol-search-architecture` @ `8ee271a`, ; ทั้งหมด fast-forward เข้า `main` @ `42d44a9` ตามคำสั่งผู้ใช้ 2026-11-29)

## Environment ที่ใช้รัน
- macOS (Darwin 25.6.0, arm64), Python 3.15.2 (system) + venv `.local/venv` (`jsonschema==4.26.0` จาก `requirements-contracts.txt`)
- Apple clang 21.0.0, ld-1267, Node v24.21.0

## Slice 0 — baseline, kit overlay, skills (2026-11-29)

| ขั้น | คำสั่ง | ผล |
|---|---|---|
| Legacy baseline **ก่อน** overlay | `python3 -m unittest discover -s gateway/{sim,gesture,voice}` | sim 7 OK, gesture 4 OK, voice 3 OK |
| ตรวจ path ชน | เทียบทุกไฟล์ใน kit กับ tree | ไม่มีไฟล์ซ้ำ — copy แบบ `cp -Rn` (ไม่ทับ) |
| Contract + legacy หลัง overlay | `.local/venv/bin/python scripts/check-rover-v1.py` | exit 0 — contracts 40 OK, sim 7, gesture 4, voice 3 |
| C++ port smoke (ค่า default) | `c++ -std=c++17 -Wall -Wextra -Werror tests/contracts/cpp_ports_smoke.cpp` | **link ล้ม** (exit 1) — ดูด้านล่าง |
| C++ compile-only | `c++ ... -c` | exit 0 |
| C++ port smoke (SDK 26.5) | `SDKROOT=/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk c++ ... && ./smoke` | exit 0 |
| Skills preview/install | `python scripts/install-rover-skills.py` แล้ว `--install` | exit 0, 12 skills ใน `.claude/skills` และ `.agents/skills` + `skills-lock.json` |
| ตรวจ skill ที่ติดตั้ง | `diff -rq` เทียบกับ clone ของ `obra/superpowers@22f0b46` | ตรงทุกไฟล์ทั้ง 12 skill ทั้งสองโฟลเดอร์; `rover-contract-first` ไม่ถูกแตะ |

**Root cause ของ C++ link ล้ม (systematic debugging):** compile-only ผ่าน → ปัญหาอยู่ที่ link ไม่ใช่โค้ด; error คือ `unknown architecture arm64e.x1` ใน `MacOSX27.0.sdk/usr/lib/libSystem.tbd` → SDK ค่าเริ่มต้นใหม่กว่า linker `ld-1267` ของ Command Line Tools; ทดสอบสมมติฐานด้วย SDK 26.5 แล้วผ่าน → เป็นปัญหา toolchain ของเครื่องนี้ ไม่แก้ในรีโป (CI บน ubuntu ใช้ g++ ไม่กระทบ)

**รีวิว Superpowers ก่อนติดตั้ง:** commit `22f0b463` (Release v7.0.2, 2026-11-03); skill ทั้ง 12 เป็น Markdown + helper script ในเครื่อง (รวม 1,934 บรรทัด); brainstorming companion server bind `127.0.0.1` โดยค่าเริ่มต้น, `rm -rf` จำกัดเฉพาะ `/tmp/*`, มีการโหลดรูปโลโก้จาก `primeradiant.com` (ปิดได้ด้วย `SUPERPOWERS_DISABLE_TELEMETRY` หรือ `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`); CLI `skills@1.9.1` มาจาก `github.com/vercel-labs/skills`

**ยังไม่ได้ตรวจ:** Arduino cross-compile, ฮาร์ดแวร์ใด ๆ

## Slice 1 — serial codec + bridge (software part) (2026-11-29)

| สิ่งที่ทำ | ไฟล์ | หลักฐาน |
|---|---|---|
| Golden fixtures ใช้ร่วมสองภาษา | `shared/rover_v1/fixtures/{valid,invalid}/*.ndjson` (valid 7 node + 4 command, invalid 36) | `tests/contracts/test_fixtures.py` RED (ไม่มีไฟล์) → GREEN 4 tests |
| Pi serial bridge + FakeTransport + PySerialTransport + port discovery | `gateway/rover_v1/serial_bridge.py` | `tests/contracts/test_serial_bridge.py` RED (ไม่มีโมดูล) → 2 fail → แก้ root cause → GREEN 25 tests |
| C++17 node codec (encode hello/telemetry/status, decode arm/drive/stop, LineReader) | `firmware/rover_v1/include/wire.hpp`, `firmware/rover_v1/src/wire.cpp` | `tests/contracts/cpp_wire_test.cpp` RED (ไม่มี header) → PASS; encode ตรง golden แบบ byte-exact, ปฏิเสธ invalid commands ทุกบรรทัด |
| Runner + CI | `scripts/check-rover-v1.py` เพิ่ม stage C++ (SKIPPED ≠ pass), workflow เพิ่ม wire test | `SDKROOT=...MacOSX26.5.sdk python scripts/check-rover-v1.py` → exit 0: contracts 69, sim 7, gesture 4, voice 3, cpp_ports_smoke 0, cpp_wire_test 0 |

**Debug record (bridge):** 2 tests ล้ม (`frames` ได้ 1 จาก 2) → trace พบ `poll()` อ่านครั้งเดียว 512 B แต่สองเฟรมยาว 647 B → แก้ให้ drain แบบมีขอบเขต (`MAX_READS_PER_POLL=16`) → เพิ่ม regression `test_poll_drains_more_than_one_read_chunk` และยืนยันว่า test นี้ล้มเมื่อจำลองพฤติกรรมเดิม (`MAX_READS_PER_POLL=1` → 0 frames)

**ตรวจว่า C++ test จับข้อผิดได้จริง:** รันด้วย root ผิด → 6 failures; mutant ที่ยอม `speed_pct:0` → test จับได้ 1 failure

**ข้อตกลงที่เพิ่ม:** reason ของ sample ที่ node ส่งได้มาจาก `Fault` เท่านั้น (`timeout`, `out_of_range`, `disconnected`, `invalid`, `not_calibrated`); C++ decoder เข้มกว่า Python: ปฏิเสธ JSON escape และ non-ASCII (ปลอดภัยฝั่ง fail-closed); float เข้ารหัส `%.7g` (float32) + ".0" สำหรับค่าจำนวนเต็ม

**ยังไม่ได้ทำ/ตรวจ (pending):**
- Arduino HAL จริงของ VL53L0X/MPU6050/KY-018/KY-032 และ cross-compile สำหรับบอร์ดจริง — ไม่มี `arduino-cli`/PlatformIO ในเครื่อง และยังไม่ยืนยันบอร์ด (C3 SuperMini หรือ DevKit V1)
- ทดสอบ `PySerialTransport` กับพอร์ตจริง — ไม่มี pyserial และไม่มีบอร์ด (โค้ด import แบบ lazy, ยังไม่เคยรัน)
- ~~CI บน GitHub ยังไม่เคยรัน~~ → ผ่านแล้ว [run 46216181368](https://github.com/Ayaiko/collision-by-chance/actions/runs/46216181368) (ดูหัวข้อ CI ด้านล่าง)
- ไม่มี motor output ใด ๆ

## Slice 2 — Pi gateway adapters + mocks (2026-11-29)

| สิ่งที่ทำ | ไฟล์ | หลักฐาน |
|---|---|---|
| `Bmp280Adapter` (Pa→hPa ครั้งเดียว, ตรวจช่วง datasheet, error → invalid/null), `FakeEnvironmentSensor` | `gateway/rover_v1/pi_adapters.py` | `tests/contracts/test_pi_adapters.py` |
| `load_keymap` (ต้องมี keymap จริง ไม่มีค่า default), `IRMissionDecoder` (repeat ไม่ start/select, repeat ของ STOP ยังหยุด, protocol/address อื่นถูกละเลย), `FakeIRReceiver` | เดียวกัน | เดียวกัน |
| `ReplayCamera`, `FakeCamera` (clock ฉีดเข้า), `CameraMonitor` (no_frame/stale/error, ปฏิเสธ frame ซ้ำหรือย้อนเวลา) | เดียวกัน | เดียวกัน |

RED (ไม่มีโมดูล) → 1 fail → ตรวจแล้วพบว่า **test เขียนผิด** (frame ที่ถูกมองว่า "เก่า" จริง ๆ ใหม่กว่า frame ล่าสุด) จึงแก้ test ให้ตรวจสิ่งที่ตั้งใจ (frame ที่ถ่ายก่อน frame ล่าสุดต้องถูกปฏิเสธ) — ไม่ได้ลดความเข้มของ assertion → GREEN 17 tests
แก้ test อีกจุดก่อนรัน: ปุ่ม STOP หลายปุ่มต้อง**อนุญาต** (ปลอดภัยกว่า) แต่ START/select ซ้ำต้องปฏิเสธ

Regression: `SDKROOT=...MacOSX26.5.sdk python scripts/check-rover-v1.py` → exit 0 (contracts 86, sim 7, gesture 4, voice 3, C++ 2/2)

**Pending:** wrapper driver จริง (smbus2/Adafruit BMP280, gpio-ir/LIRC, Picamera2) และ smoke test บน Pi จริง; keymap จริงต้องอ่านจากรีโมตด้วย `tests/08_ky022_test` หรือ ir-keytable ก่อน

## Slice 3 (บางส่วน) — model manifest (2026-11-29)

`gateway/rover_v1/model_manifest.py` + `tests/contracts/test_model_manifest.py`: RED (ไม่มีโมดูล) → GREEN 6 tests — ปฏิเสธโมเดลที่ลำดับ label ไม่ตรง `classes.json`, input shape/dtype ต่าง, ไม่ประกาศ normalization, หรือมี metrics โดยไม่ระบุ evaluation set

**Pending ทั้งหมดของ slice 3:** dataset, การฝึก, OpenCV ROI extractor, CNN inference, benchmark บน Pi — ไม่มี OpenCV/numpy/TFLite ในเครื่องและยังไม่มีภาพจริง ไม่มีตัวเลข accuracy/FPS ใด ๆ

## Slice 4 — mission, navigator, simulated scenes, command owner (2026-11-29)

| สิ่งที่ทำ | ไฟล์ |
|---|---|
| `MissionController` (IDLE→READY→EXPLORE→VERIFY→FOUND; BLOCKED/FAULT/STOPPED latched จนกว่า reset), ยืนยันด้วย frame ต่างกัน ≥ N ภายใน window, หยุดก่อน verify, low-confidence/unknown/decoy ไม่จบภารกิจ, กล้องไม่ ok → FAULT, sensor วิกฤต invalid → FAULT, search timeout → BLOCKED | `gateway/rover_v1/mission.py` |
| `ForwardNavigator` — bench policy: FORWARD หรือ STOP เท่านั้น | เดียวกัน |
| `CorridorScene` — ฉาก 1 มิติ (simulated) สำหรับ target/decoy/wall/camera-loss | เดียวกัน |
| `CommandOwner` — ผู้สร้างคำสั่งเคลื่อนที่ทางเดียว: arm session ใหม่ → รอ status accepted → drive (seq เพิ่ม, TTL ≤ 300), STOP ส่งครั้งเดียว, LEFT/RIGHT/REVERSE ถูกปฏิเสธ, ไม่มีคิว | เดียวกัน |

`tests/contracts/test_mission.py`: RED (ไม่มีโมดูล) → 1 fail → trace: frame แรกหลุด window ถูกต้อง แต่ verify window คงที่ก็หมดพอดี จึงกลับ EXPLORE ตามแบบ (ซึ่ง test `test_unconfirmed_candidate_resumes_explore` กำหนดไว้แล้ว) → ปรับ assertion ให้ตรงเจตนา (ต้องไม่ FOUND + ต้องเป็น EXPLORE/not_confirmed) และเพิ่ม `test_three_frames_inside_window_confirm` → GREEN 26 tests

Regression: `SDKROOT=...MacOSX26.5.sdk python scripts/check-rover-v1.py` → exit 0 (contracts 118, sim 7, gesture 4, voice 3, C++ 2/2)

**ข้อจำกัด:** ผลฉากเป็น simulation เท่านั้น ไม่ใช่หลักฐานการวิ่งจริง; ยังไม่มี stop-turn-scan/backtracking (ต้องมี clearance test จริงและหลักฐานตำแหน่งทางแยกก่อน); ยังไม่มี E2E ที่มี node จำลองตอบ status ผ่าน serial (ทดสอบ CommandOwner กับ bridge + status ที่ป้อนเอง)

## Slice 5 — rover/v1 MQTT mapping + cloud sync (2026-11-29)

| สิ่งที่ทำ | ไฟล์ |
|---|---|
| `EventMapper`: telemetry → 4 node topics, status → control/status, hello → heartbeat, link_lost → heartbeat `connected:false`, gateway/AI/mission events ตรวจ field ตาม `mqtt-topics.json`; ค่าที่ invalid เป็น null; ปฏิเสธ command frame, topic `command`, และ legacy namespace `rover/...`; `simulated` ต้องระบุชัดเสมอ | `gateway/rover_v1/events.py` |
| `EventPublisher` (QoS 0 node/heartbeat, QoS 1 events, ไม่ retain), `FakeEventBus` | เดียวกัน |
| `CloudSync`: enqueue ไม่ทำ I/O, downsample telemetry ต่อ (device, topic), event ไม่ downsample, dedupe event_id, จำกัดจำนวน/ไบต์ (ทิ้ง telemetry เก่าสุดก่อน), flush แยกต่อ device, backoff แบบทวีคูณมีเพดาน, ไม่มีช่องทางรับคำสั่ง; `thingsboard_payload` ใช้ timestamp เดิม | `gateway/rover_v1/cloud_sync.py` |

`tests/contracts/test_events_cloud.py`: RED (ไม่มีโมดูล) → 1 error: test เรียก `gateway_event` โดยไม่ส่ง `simulated` (TypeError มาก่อน ValueError ที่ต้องการทดสอบ) → แก้ test ให้ส่ง `simulated` และ**เพิ่ม** assertion ว่าการไม่ระบุ `simulated` ต้อง error (ไม่ใส่ค่า default ใน code) → GREEN 21 tests

Regression: exit 0 (contracts 139, sim 7, gesture 4, voice 3, C++ 2/2)

**Pending:** adapter Mosquitto จริง (paho), ACL/loopback, ThingsBoard HTTPS sender + credentials (`rover01`/`gateway01`), dashboard, buffer แบบ durable บนดิสก์ (ตอนนี้อยู่ในหน่วยความจำ)

## Slice 6 (ส่วน portable) — node safety controller (2026-11-29)

`firmware/rover_v1/include/safety.hpp`, `firmware/rover_v1/src/safety.cpp`: `SafetyController` เป็นผู้เดียวที่เรียก `MotorDriver::apply`; constructor เรียก `disable()` (safe boot); arm ไม่ขยับมอเตอร์; drive รับเฉพาะ FORWARD ≤ 25%; duplicate seq ไม่ต่อ lease; หยุดเมื่อ lease หมด, sensor stale/invalid, ระยะ ≤ 350 mm, KY-032 เจอวัตถุ, เอียง > 15° หรือมุมไม่มีค่า, malformed, link lost, driver fault, wrong boot/session; session/recent-seq เก็บแบบ bounded (8/16)

`tests/contracts/cpp_safety_test.cpp`: ทุกกรณีใน `GateTests` ของ oracle Python ถูก port มา + กรณีเฉพาะ node (link lost, driver fault, unknown observed seq, arm ซ้ำ, constructor ปิดมอเตอร์) — RED (ไม่มี header) → compile error (ลืม `<initializer_list>` ใน test) → PASS
Mutation check: ลบการกัน duplicate seq → 3 failures; ลบ `disable()` ตอน boot → 2 failures

Regression: exit 0 (contracts 139, sim 7, gesture 4, voice 3, C++ 3/3)

**Pending (ห้ามทำเองอัตโนมัติ):** MotorDriver จริง + GPIO/PWM (ยังไม่เลือก driver), Arduino main loop ที่เชื่อม HAL + codec + safety, cross-compile, ทดสอบยกล้อ — ต้องได้รับอนุญาตจากผู้ควบคุมและมี physical cutoff ก่อน; ค่าธรณี 350 mm / 300 ms / 15° / 25% ยังไม่ได้ calibrate

## Cloud — ThingsBoard provisioning + sender (2026-11-29)

`gateway/rover_v1/thingsboard.py`, `scripts/setup-thingsboard.py`, `docs/thingsboard-setup.md`; tests `tests/contracts/test_thingsboard.py`: RED (ไม่มีโมดูล) → GREEN 9 tests (HTTP จำลอง): สร้าง/ใช้ device เดิม, dry-run ไม่เปลี่ยนสถานะ, error ไม่รั่ว key, บังคับ HTTPS, ไฟล์ token mode 600 ไม่มี API key, sender ใช้ device token เท่านั้น
CLI ตรวจ error path ด้วย key ปลอมและ host ที่ไม่มีจริง (ไม่ได้ติดต่อ ThingsBoard จริง): http ถูกปฏิเสธ, `--out` ใน repo ถูกปฏิเสธ, host ไม่มีจริงรายงาน network error
Header `X-Authorization: ApiKey <key>` ตามเอกสาร ThingsBoard (REST API / API Keys, ≥ 4.3)

**ไม่ได้ใช้ API key ที่ผู้ใช้ส่งมาในแชต** และไม่ได้บันทึกลงไฟล์ใด ๆ (ตรวจด้วย grep ทั้ง tracked และ untracked ไม่พบ) — ผู้ใช้ต้องรันสคริปต์เองและควร revoke key นั้น เพราะอยู่ในบันทึกแชตแล้ว

Regression: exit 0 (contracts 148, sim 7, gesture 4, voice 3, C++ 3/3)

## CI บน GitHub (2026-11-29)

- Trigger: push `main` @ `42d44a9` (fast-forward จาก `81a3e33`) → [run 46216181368](https://github.com/Ayaiko/collision-by-chance/actions/runs/46216181368), job `python-contracts` 13 s, conclusion **success**
- `python scripts/check-rover-v1.py`: contracts 148, gateway/sim 7, gateway/gesture 4, gateway/voice 3, cpp_ports_smoke / cpp_wire_test / cpp_safety_test ทั้งหมด EXIT 0
- step g++ แยก: ports smoke (`-Wall -Wextra -Werror`), wire และ safety (`+ -Wshadow -Wconversion`) ผ่าน
- คำเตือน: `actions/checkout@v4`, `actions/setup-python@v5` target Node 20 (deprecated) — ยังไม่ล้ม
- ระดับ: unit/contract/native C++ บน Linux เท่านั้น — ไม่ใช่ Arduino cross-compile และไม่ใช่ฮาร์ดแวร์

## ThingsBoard — รันกับบัญชีจริง (2026-11-29)

ผลรันจริงกับ `https://thingsboard.cloud` (2026-11-29, ผู้ใช้รันเองในเครื่อง macOS):
- `--dry-run`: key ผ่านการยืนยันตัวตน, `rover01` / `gateway01`: `would_create` — ไม่สร้างอะไร
- `--smoke`: `rover01` created (id `7aa10360-ebb0-11f1-9a44-493a121968cd`), `gateway01` created (id `7c1c58c0-ebb0-11f1-ab4e-dfd4fe9de952`); device token บันทึกที่ `~/.config/rover-gateway/thingsboard.json` (mode 600, นอก repo); API key ไม่ถูกเก็บ; smoke telemetry (`simulated: true`) — `accepted` ทั้งสอง device
- ระดับ: ยืนยันการเชื่อมต่อ/สิทธิ์/การรับ telemetry ของ ThingsBoard เท่านั้น — ไม่ใช่ข้อมูลเซนเซอร์จริง; `CloudSync` บน Pi ยังไม่เคยส่งจริง
- ค้าง: dashboard, quota, revoke API key (ผู้ใช้), รัน sender จาก Pi

## ThingsBoard dashboard (2026-11-29)

`gateway/rover_v1/tb_dashboard.py`, `shared/rover_v1/thingsboard/rover-dashboard.json`, `scripts/setup-thingsboard.py --dashboard / --export-dashboard`; test `tests/contracts/test_tb_dashboard.py`
- RED: `ModuleNotFoundError` (ยังไม่มีโมดูล) → GREEN 14 tests; ระหว่างทาง test ห้าม `rpc` จับคำใน description ได้ → แก้ข้อความ
- รูปแบบ widget อ้างอิง demo dashboard ของ ThingsBoard v4.4.1 (`thermostats.json`, `rule_engine_statistics.json`) — ดึงมาดูโครงสร้างเท่านั้น ไม่ได้ vendor ไฟล์
- Mutation check: เพิ่ม key `valid` (กำกวม), key ของอีก device, widget ควบคุม → test จับได้ทั้ง 3
- พบข้อจำกัด: field ซ้ำข้าม topic (`valid`, `reason`, `sample_ms`) ทับกันเมื่อ CloudSync รวมเป็น device เดียว → ไม่ใช้ใน dashboard, เปิด open-question #23
- Regression: contracts ของ rover v1 162 tests OK (137 + 25), legacy sim 7 / gesture 4 / voice 3 OK, C++ 3/3 OK — `scripts/check-rover-v1.py` รวม exit 1 **เพราะ `tests/contracts/test_ssh_pi.py` (งาน SSH ของ session อื่นที่ยังไม่ commit) ล้ม 6 ข้อ** ไม่เกี่ยวกับ dashboard
- ยังไม่ได้: import/สร้าง dashboard ในบัญชีจริงและดูว่า widget render ถูก

## MQTT adapter, broker v1, Pi gateway service (2026-11-29, branch `feat/rover-v1-mqtt`)

แผน: [docs/plans/2026-11-29-rover-v1-mqtt-gateway.md](plans/2026-11-29-rover-v1-mqtt-gateway.md) · คู่มือ: [docs/gateway-v1.md](gateway-v1.md)

เครื่องมือที่ติดตั้งเพิ่ม (ในเครื่องนี้): `paho-mqtt==2.1.0` ใน `.local/venv`, Mosquitto 2.1.4 จาก Homebrew (ไม่ได้เปิดเป็น service); CI ติดตั้ง `mosquitto` จาก apt + paho จาก `requirements-contracts.txt`

| ชิ้น | RED → GREEN | หมายเหตุ |
|---|---|---|
| `mqtt_adapter.MqttEventBus` | `ModuleNotFoundError` → 20 tests | publish-only, loopback, QoS0 drop/QoS1 คิว paho, ไม่ retain, รอส่งก่อน disconnect |
| `broker_config` + `setup-mosquitto-v1.py` | `ModuleNotFoundError` → 10 tests | test แรกล้มเพราะ test เขียนชื่อ user ตายตัว (`rover-gateway` แทน `rover-gateway-v1`) → แก้ test; hash จริงด้วย `mosquitto_passwd` |
| `cloud_map` (ปิด #23) | 8 tests | `simulated` ใช้ร่วมโดยตั้งใจ — test ยกเว้นเฉพาะ key นี้ |
| `CloudSync` lock + `BackgroundFlusher` | RED จริง: `deque.remove(x): x not in deque` เมื่อ eviction ระหว่างส่ง → GREEN 5 tests | ส่ง HTTP นอก lock |
| `service.GatewayService` | `ModuleNotFoundError` → GREEN 14 tests | พบ mismatch: `IRMissionDecoder.event()` มี `target_class` แต่ topic contract ไม่มี → service ส่งเฉพาะ field ตาม contract (ไม่แก้ contract); test cloud เดิมผิด (flush ล้างคิวแล้ว) → แก้ให้บันทึกที่ส่งจริง |
| `sim_node` | RED จริง: `observation_from_future` (อ่าน clock 2 ครั้งต่อ frame) — เจอใน E2E แบบสุ่ม → reproduce ด้วย clock ที่เดินทุกครั้งที่อ่าน → อ่าน clock ครั้งเดียว | |
| E2E `test_mqtt_e2e.py` | ล้มครั้งแรก: status STOP สุดท้ายไม่ถูก publish ตอนปิด → เพิ่ม `drain()` + รอ publish ก่อน disconnect | Mosquitto จริง + paho จริง + ESP32 จำลอง |

Mutation checks (service): ลบ `allow_motion` gate, ลบ freshness check, ลบ live/simulated check, ลบ STOP ทันทีจากรีโมต → test จับได้ทั้งหมด (ข้อสุดท้ายรอดในรอบแรก → เพิ่ม test "STOP ถึง node แม้ปิด motion")

Independent review (subagent อ่านอย่างเดียว) → แก้: QoS1 ตอน offline (paho rc 4 แต่ยังเก็บไว้) ถูกนับว่าทิ้ง → นับเป็น `queued_offline`; exception จาก serial write/detector/sensor ทำให้ loop ล้ม → `_guard` ต่อ stage + พยายาม STOP; ลบ batch จากคิวแบบ O(n) ด้วย set; batch ที่ server ปฏิเสธถาวร (400/413) ถูกทิ้งแทนการ retry ไม่สิ้นสุด; ไม่ส่งค่า `null` ไป ThingsBoard; setup ไม่ทิ้ง `~/.config` เป็นของ root; test E2E ไม่ผ่านเองเมื่อ timeout และไม่พึ่ง sleep คงที่

ผลล่าสุด: `SDKROOT=…MacOSX26.5.sdk .local/venv/bin/python scripts/check-rover-v1.py` → exit 0: contracts 228 (รวม E2E 3 tests กับ broker จริง, ไม่มี skip), sim 7, gesture 4, voice 3, C++ 3/3; E2E รันซ้ำ 3 รอบผ่านทุกรอบ; `git diff --check` สะอาด

**ไม่ได้ทดสอบ:** รันบน Raspberry Pi, ESP32 จริง, `PySerialTransport` กับพอร์ตจริง, ThingsBoard ด้วยข้อมูลจากโหมด live, broker restart ระหว่างรัน, Python 3.11 (CI จะรัน)

## Reactive navigation v1b (2026-11-29, branch `feat/rover-v1-navigation`)

แผน: [docs/plans/2026-11-29-rover-v1-reactive-navigation.md](plans/2026-11-29-rover-v1-reactive-navigation.md) · คู่มือ + ผล: [docs/navigation-v1.md](navigation-v1.md)

| ชิ้น | RED → GREEN | หมายเหตุ |
|---|---|---|
| `navigation.py` (scorer, history, yaw, 15 states) | `ModuleNotFoundError` → 31 tests | ระหว่างจูนกับซิม เพิ่ม: retreat ตาม arc ที่กวาดแล้ว, cone-exit, corridor veto, IMU bump, รอสิ่งกีดขวางเคลื่อนที่ |
| `sim_world.py` + closed loop | trial run แรก: success 44 %, ชน 5 → พบสาเหตุ: หมุนเข้าหาผนังแล้วติด, side-swipe นอกกรวย ToF, `out_of_range` ในที่โล่ง | ไม่ปลอมให้ out_of_range เป็นค่าโล่ง — บันทึกเป็น open-question #26 |
| service integration | 3 tests | `select_bottle` ทำให้ keymap เดิมพัง (`missing_action`) → ทำเป็น optional (regression test เดิมผ่าน) |
| `vision.py` | 6 tests | พบเองตอน review: ค่าเฉลี่ย hue ของสีแดงวนรอบ 0 → เปลี่ยนเป็น mask ต่อสี |

Mutation checks (navigation): ลบ turn-clear ระหว่าง scan, guard ไม่หมุนถ้าไม่ commission, cone-exit → **รอดรอบแรก** → เพิ่ม 3 tests แล้วจับได้; comm fault, admissibility, corridor veto, tilt, distinct frames, wrong label, bump, move safety → จับได้ตั้งแต่แรก; ลบ retreat-to-origin รอด (fallback ไป arc ก่อนหน้ายังปลอดภัย)

Independent review (subagent อ่านอย่างเดียว, ทำซ้ำด้วยสคริปต์) → แก้ + regression test: (1) retreat หมุนโดยไม่เช็ค KY-032/ระยะหน้า → ต้องผ่าน `_turn_clear` ทุก tick; (2) `_retreat_target` ค้างข้าม RECOVERY แล้วถูกใช้ในกรอบ yaw ใหม่ → ล้างเมื่อออกจาก RECOVERY และเมื่อ bump; (3) yaw ค้างหลัง node reboot (เวลาย้อน) → `FAULT imu_time_reversed`; เล็ก: `_blocked_since` ค้าง, verify timer รีเซ็ตเมื่อ reason เปลี่ยน, `reset()` ไม่ล้างเป้าหมาย, evaluator นับสำเร็จถ้า frame เดียวจริง → ต้องจริงทุก frame + เพิ่ม success-without-collision; บันทึกข้อจำกัด: รถซิมกลม, live ไม่ส่ง frame_ms/observation_ms

Benchmark (simulation, seeds 100–135 held-out; seeds 0–39 ใช้จูน) หลังแก้ review: 3.2 × 2.4 m success 69.4 % / incorrect 0 % / ชน 1 · 4.0 × 3.0 m 63.9 % / 0 % / ชน 2 — `docs/rover-v1-navigation-benchmark.json`

ผลล่าสุด: `SDKROOT=…MacOSX26.5.sdk .local/venv/bin/python scripts/check-rover-v1.py` → exit 0: contracts 296, sim 7, gesture 4, voice 3, C++ 3/3

**ไม่ได้ทดสอบ / pending:** การหมุนหรือการนำทางใด ๆ บนรถจริง, commissioning การหมุน, OpenCV + numpy (ไม่ได้ติดตั้ง) และโมเดล pretrained สำหรับขวด (ไม่ได้ดาวน์โหลด), PNG ของ state diagram (ต้องใช้ mermaid-cli), CI บน GitHub (ผู้ใช้สั่งไม่ทำงาน CI)
