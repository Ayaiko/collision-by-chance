# Log

## [2026-11-29] init | สร้าง wiki และ ingest รายการเซนเซอร์
- เพิ่ม raw: `raw/2026-11-29-sensor-spec.md`
- สร้าง: AGENTS.md, index, overview, open-questions, hardware/actuators, sensors/ (7 หน้า)
- อ้างอิงข้อมูลขา/ที่อยู่จาก `docs/wiring.md`, `docs/mqtt-contract.md`, `tests/03–08`
- พบข้อขัดแย้งตำแหน่ง KY-018 / BMP280 ระหว่างสเปกล่าสุดกับรีโป → บันทึกใน open-questions #1

## [2026-11-29] ingest | สถาปัตยกรรม Autonomous Symbol Search Rover
- เพิ่ม raw: `raw/2026-11-29-rover-architecture.md` (สำเนาไปที่ `docs/architecture.md` ด้วย)
- AGENTS.md: กำหนดสถานะ proposed/implemented/tested/pending/legacy และโครงหน้าใหม่
- เขียนใหม่: overview, open-questions, sensors/* ทั้ง 7, hardware/actuators
- สร้าง: architecture/{decisions,communication,power}, ai/vision-pipeline, navigation, requirements, testing, roadmap, history, legacy
- ปิด open question ตำแหน่ง KY-018/BMP280 ด้วย ADR-08
- docs: เพิ่ม serial-contract, mqtt-contract ใหม่, diagrams/ (PNG + .mmd); ย้ายสัญญาเดิมไป docs/legacy/mqtt-wifi-bench.md; ปรับ wiring, README, gateway/README; ติดป้าย legacy ที่ sim/gesture/voice
- ไม่มีการเปลี่ยนผลทดสอบเดิม และไม่มีผลทดสอบใหม่

## [2026-11-29] ingest | interface kit v1 + implementation slices 0–6 (software)
- แหล่งใหม่: `docs/rover-v1-interfaces.md`, `shared/rover_v1/*` (kit), ผลรันใน `docs/rover-v1-progress.md`
- เขียนใหม่: architecture/communication (serial v1, rover/v1 topics, ThingsBoard), navigation (states v1, CommandOwner)
- อัปเดต: sensors/* (topic + field v1, สิ่งที่มีในรีโป), history (commit v1), testing (automated suites), roadmap (สถานะ slice), legacy (ร่าง serial/MQTT, SCAN/BACKTRACK), open-questions #17–22, index, AGENTS
- ไม่มีผลฮาร์ดแวร์ใหม่ — ทุกผลเป็น unit/mock/sim/native C++

## [2026-11-29] update | merge เข้า main + CI บน GitHub ครั้งแรก
- `main` fast-forward ไป `42d44a9` ตามคำสั่งผู้ใช้; CI [run 46216181368](https://github.com/Ayaiko/collision-by-chance/actions/runs/46216181368) ผ่าน (contracts 148, legacy 14, C++ 3/3, g++ `-Wconversion`)
- อัปเดต: testing, roadmap, history, open-questions (ปิด #18, #22), `../docs/rover-v1-progress.md`
- ไม่มีผลฮาร์ดแวร์ใหม่

## [2026-11-29] update | ThingsBoard provisioning กับบัญชีจริง
- ผู้ใช้รัน `scripts/setup-thingsboard.py` (`--dry-run` แล้ว `--smoke`) กับ thingsboard.cloud: สร้าง `rover01`, `gateway01`; smoke telemetry (simulated) accepted
- อัปเดต: architecture/communication, history, roadmap, open-questions (ปิด #14, ลด #20), `../docs/thingsboard-setup.md`, `../docs/rover-v1-progress.md`, README
- ไม่มีข้อมูลเซนเซอร์/ฮาร์ดแวร์จริง

## [2026-11-29] update | ThingsBoard dashboard
- เพิ่ม dashboard JSON + `scripts/setup-thingsboard.py --dashboard` (tested unit, ยังไม่ import จริง)
- อัปเดต: architecture/communication, testing, roadmap, open-questions (#20, เพิ่ม #23 key ชนกัน), `../docs/thingsboard-setup.md`, `../docs/rover-v1-progress.md`

## [2026-11-29] implement | MQTT adapter + broker v1 + Pi gateway service
- เพิ่ม: `mqtt_adapter`, `broker_config` + `setup-mosquitto-v1.py`, `cloud_map` (ปิด #23), `service`, `runner` + `run-gateway-v1.py`, `sim_node`; CloudSync ส่งนอก lock + BackgroundFlusher; dashboard เพิ่มคอลัมน์ validity
- ทดสอบ: unit + E2E กับ Mosquitto 2.1.4/paho 2.1.0 จริง + ESP32 จำลอง — ไม่ใช่ผลบน Pi หรือฮาร์ดแวร์
- อัปเดต: architecture/communication, roadmap, testing, open-questions (#23 ปิด, เพิ่ม #24–25), index, `../docs/gateway-v1.md`, `../docs/rover-v1-progress.md`

## [2026-11-29] update | แก้ข้อกำหนด: reactive search ในพื้นที่ไม่มีโครงสร้าง (ไม่ใช่เขาวงกต)
- แหล่งใหม่: คำสั่งผู้ใช้ "Unstructured Environment Navigation PoC", `../docs/navigation-v1.md`, `../docs/rover-v1-navigation-benchmark.json`
- เขียนใหม่: navigation (v1b 15 states, scoring, safety การหมุน, simulator, benchmark)
- อัปเดต: overview, AGENTS, sensors/vl53l0x (out_of_range), testing (5 suites ใหม่), roadmap (slice 4), index, open-questions (#6 ปรับ, เพิ่ม #26–#30)
- ผลใหม่เป็น simulation/unit เท่านั้น — ไม่มีผลฮาร์ดแวร์; การหมุนบนรถจริงยังปิด

## [2026-11-29] test | ตรวจป้ายบน Raspberry Pi
- ทดสอบตรวจป้ายจากไฟล์บน Pi 5 ด้วย OpenCV และ MobileNetV2 [ผลและหลักฐาน](../docs/vision-poc/README.md)
