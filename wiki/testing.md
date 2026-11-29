---
id: testing
type: testing
sources: [raw/2026-11-29-rover-architecture.md, ../docs/environment-report.md, ../gateway/sim/README.md, ../gateway/voice/README.md, ../gateway/gesture/README.md]
updated: 2026-11-29
---

# Testing

## Acceptance tests ของสถาปัตยกรรมใหม่ (T01–T10)
ทุกข้อยัง **pending** — ผลที่คาดไว้คือสิ่งที่ต้องพิสูจน์ ไม่ใช่สิ่งที่ผ่านแล้ว

| ID | ทดสอบ | ผลที่ต้องเห็น | สถานะ | ของที่มีอยู่ช่วยได้ |
|---|---|---|---|---|
| T01 | 4 เซนเซอร์ ESP32 + 2 เซนเซอร์ Pi | ค่าจริง หน่วยถูก ที่อยู่ I²C ถูก | pending | sketch `tests/02–08` (compile ผ่าน, ยังไม่รันบนฮาร์ดแวร์); BMP280/KY-022 ต้องเขียนใหม่ฝั่ง Pi |
| T02 | USB Serial bridge / ข้อมูลเสีย | รับ telemetry, ปฏิเสธเฟรมเสีย, reconnect ปลอดภัย | pending | — |
| T03 | กำแพงหน้า / สิ่งกีดขวางกะทันหัน | หยุดเองก่อนชน, log ToF/KY-032 | pending | กฎหยุดใน `gateway/sim` (sim) |
| T04 | อุโมงค์มืด / ทางลาด | การตอบสนองแสง/IMU และโหมดระวัง | pending | — |
| T05 | BMP280 / รีโมต IR | ข้อมูลสภาพแวดล้อมสด, รหัสเลือกภารกิจ/หยุดแยกกันได้ | pending | — |
| T06 | 3 เป้าหมาย + ตัวลวง | เลือกภารกิจถูก, ปฏิเสธตัวลวง, หยุดที่เป้าหมายที่ยืนยัน | pending | — |
| T07 | กล้องหรือ serial หลุด | safe hold/stop, ไม่ replay คำสั่งเก่า | pending | watchdog/lease ใน `gateway/sim` (sim) |
| T08 | cloud ล่มและกลับมา | ภารกิจในรถไม่กระทบ, buffer แล้ว sync ต่อ | pending | — |
| T09 | MQTT + dashboard | ข้อมูลจริงจาก ≥ 3 source topic และเรียกย้อนหลังได้ | pending | — |
| T10 | ไฟ/น้ำหนักบรรทุก | 4 มอเตอร์แบกได้, ไม่ brownout/ร้อนเกิน/กระแสอันตราย | pending | — |

ระดับการทดสอบที่ควรไล่: unit → mock/sim → bench (ยกล้อ) → floor (ความเร็วต่ำ) → mission

## Automated tests ของ v1 (ไม่ต้องมีฮาร์ดแวร์)

คำสั่งเดียว: `python scripts/check-rover-v1.py` (ดู [progress](../docs/rover-v1-progress.md) สำหรับผลรันแต่ละครั้ง)

| Suite | ครอบคลุม | ระดับ |
|---|---|---|
| `tests/contracts/test_v1.py` (kit) | wire codec + safety oracle (`Gate`) | unit |
| `test_fixtures.py` | golden NDJSON ใช้ร่วม Python/C++ | contract |
| `test_serial_bridge.py` | framing, reboot, seq, link timeout, arm→drive gate, discovery | unit (FakeTransport) |
| `test_pi_adapters.py` | BMP280, IR keymap/decoder, camera replay/monitor | unit (driver จำลอง) |
| `test_model_manifest.py` | class order/input/normalization/metrics | unit |
| `test_mission.py` | state machine, navigator, corridor scenes, CommandOwner | unit + sim |
| `test_navigation.py` | reactive navigation: scoring/admissibility, history, yaw, 15 states, scan/turn safety, retreat, verify, faults, low light | unit (turntable จำลอง) |
| `test_sim_world.py` | arena 2-D: ToF/KY-032/IMU/camera เทียบสัญญา, fault reasons, node gate, determinism, planner ไม่เห็น ground truth | unit (sim) |
| `test_navigation_sim.py` | closed loop: clear, blocked forward, uncommissioned turn, slip/stuck, wrong targets, missing target, ToF/IMU/camera/serial failures, low light + benchmark guard 32 seeds | integration + regression (sim) |
| `test_navigation_service.py` | mission ใหม่ใน `GatewayService` + node จำลองผ่าน serial: node ได้แค่ FORWARD/stop, IR เลือก bottle ได้ | integration (sim) |
| `test_vision.py` | classify_shape (target + confusers), bottle detector กับ net ปลอม, metadata ต้องมาจากโมเดล, targets.json ↔ classes.json | unit + contract |
| `test_events_cloud.py` | rover/v1 mapping, QoS/retain, CloudSync bounds/backoff | unit |
| `test_thingsboard.py` | provisioning, token file, HTTP sender | unit (HTTP จำลอง) |
| `test_mqtt_adapter.py` | MqttEventBus กับ paho ปลอม: auth/connect async, ไม่ subscribe, loopback, offline drop, error ไม่ throw, ไม่ retain, รอส่งก่อน disconnect | unit |
| `test_broker_config.py` | ACL ตรง contract, listener loopback+auth, ไม่เขียนทับ, hash จริงด้วย `mosquitto_passwd` | unit + tool จริง |
| `test_cloud_map.py`, `test_cloud_background.py` | key ไม่ชนกันต่อ device; ส่ง HTTP นอก lock, eviction ระหว่างส่งไม่พัง, flusher thread | unit |
| `test_gateway_service.py`, `test_sim_node.py` | loop ของ Pi: topic ครบ, IR select/start/stop, ไม่มี motion ถ้าไม่อนุญาต, STOP ถึง node เสมอ, node เงียบ → FAULT, live ปฏิเสธ mock | unit + sim |
| `test_mqtt_e2e.py` | **Mosquitto จริง + paho จริง + ESP32 จำลอง**: ทุก topic ถึง subscriber, ACL กันการเขียนของ observer และ topic command, รหัสผิด/anonymous ถูกปฏิเสธ | software integration (ข้ามถ้าไม่มี mosquitto — ไม่นับว่าผ่าน) |
| `test_tb_dashboard.py` | dashboard ตรงกับ topic/device, ไม่มี key กำกวม/widget ควบคุม/secret, ไฟล์ export ตรงกับ builder, create ไม่เขียนทับ | unit (HTTP จำลอง) |
| `cpp_wire_test.cpp` | C++ encode = golden byte-exact, decode ปฏิเสธ invalid ทุกบรรทัด, LineReader | native C++ |
| `cpp_safety_test.cpp` | SafetyController ทุกกรณีของ oracle + link lost/driver fault | native C++ (fake motor) |
| legacy `gateway/{sim,gesture,voice}` | ต้องผ่านต่อไป | unit/sim |

ผลล่าสุด (branch `feat/rover-v1-navigation`, 2026-11-29): exit 0 — contracts 296, sim 7, gesture 4, voice 3, C++ 3/3 (macOS, `SDKROOT=MacOSX26.5.sdk`); benchmark navigation (simulation) ดู [navigation-v1](../docs/navigation-v1.md)

CI บน GitHub (ubuntu, Python 3.11, g++): [run 46216181368](https://github.com/Ayaiko/collision-by-chance/actions/runs/46216181368) บน `main` @ `42d44a9` (2026-11-29) — ผ่านทุก step: contracts 148, sim 7, gesture 4, voice 3, C++ 3/3 ผ่าน runner + g++ แยกสำหรับ ports smoke, wire และ safety (`-Wshadow -Wconversion`) · หมายเหตุ: `actions/checkout@v4`/`setup-python@v5` เตือนเรื่อง Node 20 deprecated (ยังไม่ทำให้ล้ม)

ทุกอย่างข้างบน**ไม่ใช่**หลักฐานฮาร์ดแวร์ — T01–T10 ยังเป็น pending ทั้งหมด

## ผลทดสอบที่มีจริงแล้ว (ก่อนสถาปัตยกรรมใหม่)
รายละเอียดใน [history](history.md) — สรุป:

| สิ่งที่ทดสอบ | ระดับ | ผล | แหล่ง | ยังใช้ได้กับแบบใหม่? |
|---|---|---|---|---|
| คอมไพล์ sketch 10 ชุดสำหรับ ESP32-C3 | compile | ผ่านทั้ง 10 | [environment-report](../docs/environment-report.md) | ใช่ สำหรับ 01–08 (เฉพาะถ้าใช้ C3 SuperMini); 09–10 legacy |
| Serial/เซนเซอร์บนบอร์ดจริง | hardware | **ยังไม่ได้ทดสอบ** | environment-report | — |
| Mosquitto + ACL + `ping`/`stop` บน Pi จริง กับ client ESP32 จำลอง | mock | ผ่าน | environment-report | บางส่วน — สัญญา topic เป็น legacy |
| ซิมเว็บ Manual/Auto | sim | Auto หยุดที่ ToF 335 mm, ชน 0 ครั้ง | [sim README](../gateway/sim/README.md) | แนวคิด safety ใช่ |
| ซิมเสียงไทย → ขวดแดง | sim | 5/5 รอบถึงเป้า ไม่ชน, ค่ากลาง 0.87 s (Mac) | [voice README](../gateway/voice/README.md) | ไม่ — legacy |
| ท่ามือ → ซิม | sim (Mac) | ชี้ขึ้น=เดินหน้า, แบมือ/ไม่มีมือ=หยุด | [gesture README](../gateway/gesture/README.md) | ไม่ — นอกขอบเขต |

รัน unit test ที่มีอยู่:
```sh
python3 -m unittest discover -s gateway/sim -v
```
