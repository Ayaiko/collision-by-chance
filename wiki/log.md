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
