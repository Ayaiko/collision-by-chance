---
id: navigation
type: design
design: proposed (v1)
implementation: "gateway/rover_v1/mission.py — MissionController, ForwardNavigator, CorridorScene, CommandOwner: tested (unit + sim); ไม่เคยวิ่งบนรถจริง"
sources: [raw/2026-11-29-rover-architecture.md, ../docs/rover-v1-interfaces.md, ../gateway/rover_v1/mission.py, ../docs/rover-v1-progress.md]
updated: 2026-11-29
---

# Navigation และวงจรชีวิตภารกิจ (v1)

ใช้ **state machine แบบ deterministic + classical navigation** (ไม่ใช้ LLM, SLAM, RL) — navigation และ AI ส่งได้แค่ `MotionIntent` ไม่มีทางสั่ง PWM; ESP32 เป็นผู้ตัดสินสุดท้ายเรื่อง safety

## State machine ที่ implement แล้ว (v1)

![Mission state machine](../docs/diagrams/mission-state-machine.png)

| State | ความหมาย | Intent |
|---|---|---|
| `IDLE` | ยังไม่เลือกเป้าหมาย | STOP |
| `READY` | เลือกเป้าหมายแล้ว รอ START | STOP |
| `EXPLORE` | เดินหน้าเมื่อทางโล่ง | FORWARD 20% หรือ → BLOCKED |
| `VERIFY` | เห็น candidate ที่ตรงเป้า → **หยุดก่อน** แล้วรอยืนยัน | STOP |
| `FOUND` | ยืนยันด้วย frame ต่างกัน ≥ N (ค่าเริ่ม 3) ภายใน window (1000 ms) | STOP (latched) |
| `BLOCKED` | ทางไม่โล่ง หรือค้นหาครบเวลา (`search_exhausted`) | STOP (latched) |
| `FAULT` | กล้องไม่ ok (stale/no_frame/error) หรือ distance/obstacle/IMU invalid | STOP (latched) |
| `STOPPED` | ผู้ใช้กด STOP | STOP (latched) |

- latched state ออกได้ด้วย `reset()` → `IDLE` แล้ว select + start ใหม่เท่านั้น
- ผลที่ confidence ต่ำ, `unknown` หรือ decoy ไม่จบภารกิจ; verify ไม่สำเร็จในเวลา → กลับ EXPLORE (`not_confirmed`)
- ค่าตั้งต้นทั้งหมด (350 mm, 20%, 3 frames, 1000 ms, 0.7) เป็นค่า bench ที่ยังไม่ calibrate

## Bench navigator
`ForwardNavigator`: FORWARD เมื่อ distance valid > 350 mm และ KY-032 valid และไม่เจอวัตถุ ไม่งั้น STOP — **ไม่มีเลี้ยว/ถอย** จนกว่าจะมี clearance test และวัดระยะเบรกจริง

## Single command owner
`CommandOwner` เป็นทางเดียวที่สร้างคำสั่งเคลื่อนที่: ไม่มี link → ไม่ส่ง; FORWARD → `arm` session ใหม่ (ผูก `observed_seq` ล่าสุด) → รอ `status` accepted → `drive` (seq เพิ่ม, TTL 300) ทีละคำสั่ง; STOP → `stop` ครั้งเดียวแล้วลืม session; LEFT/RIGHT/REVERSE ถูกปฏิเสธ; ไม่มีคิว

## Simulated scenes
`CorridorScene` (1 มิติ, `simulated=True`): target หยุดก่อนถึง, decoy ถูกผ่าน, เจอแต่ decoy → BLOCKED ที่กำแพงโดยไม่ชน, กล้องหลุด → FAULT — เป็น simulation เท่านั้น

## ยังไม่ได้ทำ (proposed/pending)
- SCAN / BACKTRACK / DFS-Trémaux — ต้องมีหลักฐานตำแหน่งทางแยก (ป้าย ID หรือ encoder) และทดสอบการหมุนจริงก่อน; ToF ตัวเดียวด้านหน้าวัดด้านข้างพร้อมกันไม่ได้; IMU อย่างเดียวไม่ให้ตำแหน่งสัมบูรณ์
- E2E ที่ node จำลองตอบ status ผ่าน serial และการวิ่งจริงที่ความเร็วต่ำ (ต้องได้รับอนุญาต + physical cutoff)

## ปุ่มรีโมต IR (KY-022) — keymap ต้องอ่านจากรีโมตจริง
| ปุ่ม (เสนอ) | event |
|---|---|
| 1 / 2 / 3 | `select` → `green_circle` / `red_triangle` / `blue_square` |
| OK | `start` |
| ปุ่มที่กำหนด (หลายปุ่มได้) | `stop` (repeat ของ STOP ยังหยุด) |
| (optional) | `reset` |

`IRMissionDecoder` ละเลย repeat ของ select/start, protocol/address อื่น และรหัสที่ไม่รู้จัก — `load_keymap` ไม่มีค่า default

## ลำดับสิทธิ์
1. safety ภายใน ESP32 (obstacle/watchdog/cutoff) 2. STOP จากผู้ใช้ 3. สถานะภารกิจ 4. navigation — cloud ล่มอย่างเดียวไม่หยุดภารกิจในรถ

## ของเดิม (legacy)
`gateway/sim` (Manual/Auto, lease 300 ms) และ `roverctl.py auto-preview` — tested ในซิม/mock ใช้อ้างอิงแนวคิด watchdog ได้ ([legacy](legacy.md))
