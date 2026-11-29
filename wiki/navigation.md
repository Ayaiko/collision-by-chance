---
id: navigation
type: design
design: "v1b reactive search (2026-11-29) แทนแนว maze/DFS เดิม"
implementation: "gateway/rover_v1/navigation.py (ReactiveNavigationMission), sim_world.py, vision.py — tested (unit + sim + service integration); mission.py forward-only bench ยังอยู่ — ไม่เคยวิ่งบนรถจริง"
sources: [../docs/navigation-v1.md, ../docs/rover-v1-interfaces.md, ../gateway/rover_v1/navigation.py, ../docs/rover-v1-navigation-benchmark.json]
updated: 2026-11-29
---

# Navigation และวงจรชีวิตภารกิจ

> **แก้ข้อกำหนด 2026-11-29:** สนามคือ **พื้นที่ในอาคารที่ไม่รู้จักและไม่มีโครงสร้าง** (สิ่งกีดขวางวางสุ่ม หมุนมุมใดก็ได้ ทางแคบ มุมอับ วัตถุหลอก) — **ไม่ใช่เขาวงกต** ไม่มีทางเดิน/ทางแยก/grid/เส้นทาง/marker/ตำแหน่งสัมบูรณ์ ภารกิจหลักคือหาและยืนยันเป้าหมายที่เลือก (`green_circle`, `red_triangle`, `blue_square`, `bottle`) ไม่ต้องหาทางออก รายละเอียดเต็ม + ผล benchmark: [navigation-v1](../docs/navigation-v1.md)

## แนวทาง: behaviour-based reactive navigation
- stop-and-scan: เดินหน้าช้าเป็นช่วง ≤ 4 s → หยุด → หมุนในที่ทีละ 25° (กรวย VL53L0X ต่อกันพอดี) วัดระยะด้วย gyro
- เลือกทิศด้วยคะแนนถ่วงน้ำหนัก: clearance − turn effort − repetition (ประวัติ 12 ครั้งล่าสุด) − uncertainty + สุ่มแบบจำกัดจาก seed
- admissibility มาก่อนคะแนน: ระยะ ≥ 600 mm, KY-032 ไม่เตือน, ทิศข้างเคียงต้องไม่มีอะไรในแนวที่ตัวรถจะกวาด; `out_of_range` = ไม่มีหลักฐาน
- recovery: ติด (ToF ไม่ลด), IMU bump, ไม่มีทิศ → scan ฝั่งเดียว 0–180°; ครบ 3 ครั้งติดกัน → `INCOMPLETE`
- ยืนยันเป้าหมาย: หยุดก่อน แล้วต้องได้ ≥ 3 frame ต่างกันภายใน 1.5 s; ผิดเป้า/ไม่มั่นใจไม่จบภารกิจ
- ไม่ใช้ DFS/Trémaux, ไม่ทำ SLAM, ไม่สมมติ odometry; seam สำหรับ mapping ในอนาคตคือ `Observation` + `NavigationDecision`

## States (ReactiveNavigationMission)
`IDLE → ARMING → EXPLORING ⇄ MOVING → OBSTACLE_STOP → SCANNING → SELECTING_DIRECTION → TURNING → EXPLORING`, `RECOVERY`, `TARGET_VERIFY → MISSION_COMPLETE`; จบแบบ `SEARCH_TIMEOUT`, `INCOMPLETE`, `FAULT`, `EMERGENCY_STOP` (latched ทั้งหมด, ไม่มี `NOT_FOUND`) — แผนภาพ: `../docs/diagrams/navigation-state-machine.mmd`

## Safety ของการหมุน (สำคัญ)
- VL53L0X มองหน้าอย่างเดียว → **มองข้าง/หลังไม่ได้**; การหมุนบนรถจริง **ปิด** จนกว่าจะมี commissioning record (`TurnProfile(commissioned=True, record_id=…)`) — ตอนนี้ทางตันบนรถจริง = `INCOMPLETE forward_blocked_turning_not_commissioned`
- ระหว่างหมุนต้องผ่านทุก tick: KY-032 ไม่เตือน, ระยะหน้า ≥ 120 mm (หรือ out_of_range), gyro valid; ติดกลางทาง → อนุญาตแค่หมุนย้อน arc ที่เพิ่งกวาดผ่าน
- ไม่ถอยหลังอัตโนมัติเลย; `GatewayService` ส่งถึง node ได้แค่ FORWARD/STOP เพราะ `Gate`/firmware ยัง forward-only
- SG90 continuous rotation ไม่ใช่ servo ควบคุมตำแหน่ง — ไม่ใช้กวาดเซนเซอร์

## Simulator และผล (simulation เท่านั้น)
`sim_world.py` ต่อยอด `CorridorScene` เป็น 2-D: กล่องหมุน, วงกลม, ทางแคบ, U-enclosure, ตัวหลอก, การบัง, โซนมืด/ลื่น, fault ของเซนเซอร์/serial/กล้อง, สิ่งกีดขวางเคลื่อนที่, seed คงที่; planner ได้แค่ข้อมูลเทียบเท่าเซนเซอร์จริง

Benchmark held-out 36 seeds: สนาม 3.2 × 2.4 m พบเป้า 69 %, จบผิดเป้า 0 %, ชน 1 · สนาม 4 × 3 m พบ 64 %, ผิด 0 %, ชน 2, timeout 8 % (รถซิมเป็นวงกลม — ไม่บอกความปลอดภัยการหมุนของแชสซีจริง) — ข้อจำกัดหลัก: ToF > 2 m เป็น invalid (open-questions #26), โซนลื่นหนีไม่ออก

## Bench policy เดิม (ยังอยู่ ใช้กับ runner ปัจจุบัน)
`MissionController` + `ForwardNavigator` (`IDLE → READY → EXPLORE → VERIFY → FOUND`, FORWARD เมื่อ > 350 mm) และ `CommandOwner` (arm → status → drive ทีละคำสั่ง, TTL 300 ms, ปฏิเสธ LEFT/RIGHT/REVERSE) — tested (unit + sim)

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
แผนแบบเขาวงกต (SCAN/BACKTRACK, DFS/Trémaux, ป้าย ID ทางแยก) ถูกแทนด้วย reactive search v1b เมื่อ 2026-11-29; `gateway/sim` (Manual/Auto, lease 300 ms) และ `roverctl.py auto-preview` — tested ในซิม/mock ใช้อ้างอิงแนวคิด watchdog ได้ ([legacy](legacy.md))
