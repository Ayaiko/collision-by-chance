---
id: navigation
type: design
design: proposed
implementation: "ยังไม่มี mission manager หรือ navigation planner — gateway/sim มี Manual/Auto แบบหยุดหน้าอุปสรรค (legacy prototype)"
sources: [raw/2026-11-29-rover-architecture.md, ../gateway/sim/README.md]
updated: 2026-11-29
---

# Navigation และวงจรชีวิตภารกิจ

ใช้ **state machine แบบ deterministic + classical navigation** (ไม่ใช้ LLM, SLAM, RL)

## หลักการ
- เริ่มที่ความเร็วต่ำ เขาวงกตแบบไม่มีวง (acyclic) / ทางแยกที่ควบคุมได้ และพฤติกรรม stop-turn-scan ด้วย ToF ด้านหน้า + การเลี้ยวทีละช่วงจาก IMU
- ToF ตัวเดียวด้านหน้า**วัดระยะด้านข้างพร้อมกันไม่ได้** — ต้องตรวจว่ามีที่ให้หมุน
- DFS/Trémaux backtracking ที่เชื่อถือได้และการจำทางแยกที่เคยผ่าน ต้องมีหลักฐานตำแหน่งเพิ่ม เช่น ป้าย ID ทางแยกที่กล้องอ่านได้ หรือ wheel encoder — **ยังไม่ยืนยันว่ามีฮาร์ดแวร์นี้**
- ห้ามสมมติว่า IMU อย่างเดียวให้ตำแหน่งสัมบูรณ์ หรือว่า A* ทำงานได้โดยไม่มี graph ที่รู้ล่วงหน้า

## State machine

![Mission state machine](../docs/diagrams/mission-state-machine.png)

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> READY: select target
    READY --> EXPLORE: start and safety checks pass
    EXPLORE --> SCAN: junction or obstacle
    SCAN --> EXPLORE: feasible heading found
    SCAN --> BACKTRACK: dead end with safe return
    BACKTRACK --> EXPLORE: return verified
    EXPLORE --> VERIFY: candidate target detected
    VERIFY --> EXPLORE: wrong or uncertain candidate
    VERIFY --> FOUND: confirmed target
    FOUND --> IDLE: reset
    EXPLORE --> SAFE_STOP: fault or stop request
    SCAN --> SAFE_STOP: unsafe clearance
    BACKTRACK --> SAFE_STOP: fault
    VERIFY --> SAFE_STOP: fault
    READY --> SAFE_STOP: fault
    SAFE_STOP --> IDLE: explicit reset
```

สถานะเผยแพร่ที่ `rover/mission/status` — ต้องกำหนดผล timeout/no-target เมื่อค้นครบขอบเขตแล้ว ห้ามวนไม่จบ

## ปุ่มรีโมต IR (KY-022) — `proposed`
| ปุ่ม | การกระทำ |
|---|---|
| 1 | เป้าหมาย `green_circle` |
| 2 | เป้าหมาย `red_triangle` |
| 3 | เป้าหมาย `blue_square` |
| OK | START |
| ปุ่มที่กำหนด | STOP |
| (optional) | RESET |

map หลังถอดรหัส protocol/address/command จากรีโมตจริงแล้วเท่านั้น — **ยังไม่มีรหัสจริง**

## ลำดับสิทธิ์
1. obstacle ภายใน / watchdog / cutoff (ESP32)
2. STOP จากผู้ใช้
3. สถานะภารกิจ
4. คำขอจาก navigation

- STOP ค้างจนกว่าจะ reset/re-arm อย่างปลอดภัย; ไม่เริ่มใหม่เองหลัง fault
- ESP32 หยุดเองเมื่อ: motor controller fault, serial เงียบ, ค่าเซนเซอร์ safety ไม่ valid/เก่า, เอียงเกินกำหนด
- Cloud ล่มอย่างเดียว → วิ่งต่อด้วย logic ในรถ และ buffer telemetry

## สิ่งที่มีในรีโป
| ของ | สถานะ | ความเกี่ยวข้อง |
|---|---|---|
| [gateway/sim](../gateway/sim/README.md) Manual/Auto, lease 300 ms, หยุดที่ ToF 350 mm | `tested` (sim + unit test) — `legacy prototype` | แนวคิด watchdog/lease และการหยุดเมื่อข้อมูลเก่าใช้ต่อได้; ยังไม่มี SCAN/BACKTRACK/VERIFY |
| `roverctl.py auto-preview` (กฎ STOP/PATH_CLEAR จาก ToF + KY-032) | `tested` (mock) — legacy contract | ตรรกะกฎใช้อ้างอิงได้ ต้องย้ายมาใช้ topic/field ใหม่ |
