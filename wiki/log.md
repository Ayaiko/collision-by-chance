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
