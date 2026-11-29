# Reactive navigation v1b — ค้นหาเป้าหมายในพื้นที่ไม่มีโครงสร้าง

> **สถานะ:** navigation ผ่าน unit และ simulation แล้ว มีโหมดอ่านเซนเซอร์และ CSI เพื่อทดสอบ planner แบบไม่สั่งมอเตอร์ — `gateway/rover_v1/navigation.py`, `sim_world.py`, `vision.py` มี unit / contract / integration / regression tests และ benchmark 36 seeds × 2 สนาม **ยังไม่เคยวิ่งบนรถจริง** การหมุนตัวบนฮาร์ดแวร์ยังปิดอยู่จนกว่าจะมี commissioning record

## แก้ข้อกำหนด: ไม่ใช่รถแก้เขาวงกต

รถสำรวจ **พื้นที่ในอาคารที่ไม่รู้จักมาก่อนและไม่มีโครงสร้าง** มีสิ่งกีดขวางวางสุ่ม (สี่เหลี่ยมหมุนมุมใดก็ได้, วงกลม), ทางแคบ, มุมอับ และวัตถุหลอก — เป้าหมายคือ **หาและยืนยันเป้าหมายที่เลือก** (`green_circle`, `red_triangle`, `blue_square`, `bottle`) ไม่ใช่หาทางออก

ไม่สมมติ: ทางเดินแบบเขาวงกต, ทางแยก, grid, เส้นทางล่วงหน้า, ตำแหน่งเป้าหมาย, ArUco, ตำแหน่งสัมบูรณ์, ground truth ของ simulator — **ไม่ใช้ DFS/Trémaux และไม่ทำ SLAM**; สมมติ PoC ในพื้นที่ปิด ราบ มีคนคุม ไม่มีบันได/ขอบตก

## Loop ต่อ tick (ทุก 100 ms ในซิม)

1. ตรวจความสดของ sensor และกล้อง (`frame_ms`, `observation_ms` บนนาฬิกา Pi)
2. ตรวจ safety ในเครื่อง (tilt, KY-032, ระยะ ≤ `stop_mm`, sensor invalid, IMU bump) — **มาก่อนการให้คะแนนทุกครั้ง**
3. ประมวลผล detection ล่าสุด → ถ้าเจอ candidate ของเป้าหมาย **หยุดก่อน** แล้ว `TARGET_VERIFY`
4. ยืนยันด้วย frame ต่างกัน ≥ 3 ภายใน 1.5 s (confidence ≥ 0.7) → `MISSION_COMPLETE`; ไม่ผ่านใน 2.5 s → กลับสำรวจ + cooldown 6 s
5. ไม่งั้น: ทางหน้าโล่ง (≥ `clear_mm + margin`) → `MOVING` ช้า ๆ ทีละ segment ≤ 4 s
6. หยุดก่อนสิ่งกีดขวาง (`clear_mm` 450) หรือเมื่อระยะ "กระโดดขึ้น" (`cone_exit`: วัตถุหลุดกรวย ToF ไปอยู่ข้างรถ)
7. หยุดแล้ว scan: หมุนในที่ทีละ 25° (กรวย ToF 25° ต่อกันพอดี) ที่ 0, ±25, ±50, ±75 วัดระยะทุกมุมด้วย gyro
8. เลือกทิศด้วยคะแนนถ่วงน้ำหนัก → `TURNING` → `EXPLORING` → `MOVING`
9. วนจนสำเร็จ / หมดเวลา (`SEARCH_TIMEOUT`) / ไปต่อไม่ได้ (`INCOMPLETE`) / fault

## State machine

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> ARMING: target selected + START
    ARMING --> EXPLORING: valid observations 300 ms
    EXPLORING --> MOVING: forward clear
    EXPLORING --> OBSTACLE_STOP: not clear / safety
    MOVING --> OBSTACLE_STOP: obstacle / cone exit / unknown range
    MOVING --> SCANNING: segment done (stop-and-scan)
    MOVING --> RECOVERY: stuck / IMU bump
    OBSTACLE_STOP --> SCANNING: turning commissioned + turn clear
    OBSTACLE_STOP --> INCOMPLETE: turning not commissioned / no turn clearance
    SCANNING --> SELECTING_DIRECTION: headings measured
    SCANNING --> RECOVERY: turn blocked (retreat swept arc) / stalled
    SELECTING_DIRECTION --> TURNING: admissible heading
    SELECTING_DIRECTION --> RECOVERY: none admissible
    TURNING --> EXPLORING: heading reached
    RECOVERY --> SCANNING: one-sided recovery scan
    RECOVERY --> INCOMPLETE: recoveries exhausted
    EXPLORING --> TARGET_VERIFY: target candidate (stop first)
    MOVING --> TARGET_VERIFY: target candidate
    SCANNING --> TARGET_VERIFY: target candidate
    TARGET_VERIFY --> MISSION_COMPLETE: 3 distinct fresh frames
    TARGET_VERIFY --> EXPLORING: not confirmed (cooldown)
    note right of IDLE
      Any active state:
      search time over -> SEARCH_TIMEOUT
      camera/serial/sensor fault -> FAULT
      operator STOP or tilt -> EMERGENCY_STOP
      low-light vision held -> INCOMPLETE
      latched; reset + select + start only
    end note
```

source: [diagrams/navigation-state-machine.mmd](diagrams/navigation-state-machine.mmd) (PNG ยังไม่ได้ render — ต้องใช้ mermaid-cli)

| State | ความหมาย | Intent |
|---|---|---|
| `IDLE` | ยังไม่เริ่ม (เลือกเป้าหมายได้) | STOP |
| `ARMING` | รอ observation valid ต่อเนื่อง 300 ms | STOP |
| `EXPLORING` | ประเมินทางหน้า | → MOVING/OBSTACLE_STOP |
| `MOVING` | เดินหน้าช้า (20%, มืด/ใกล้ → 12%) segment ≤ 4 s | FORWARD |
| `OBSTACLE_STOP` | หยุดหน้าสิ่งกีดขวาง / sensor hold / รอสิ่งกีดขวางเคลื่อนที่ผ่าน (≤ 5 s) | STOP |
| `SCANNING` | หมุนในที่เป็นช่วง ๆ + settle + วัดระยะ | LEFT/RIGHT/STOP |
| `SELECTING_DIRECTION` | ให้คะแนนทุกทิศที่วัดได้ | STOP |
| `TURNING` | หมุนไปทิศที่เลือก (gyro, timeout ต่อ 45°) | LEFT/RIGHT |
| `RECOVERY` | ติด/ไม่มีทิศ/ชน (IMU bump) → scan ฝั่งเดียว 0–180° ทีละ 30°; หรือหมุนย้อน arc ที่เพิ่งกวาดผ่าน | STOP/LEFT/RIGHT |
| `TARGET_VERIFY` | หยุดแล้วยืนยันหลาย frame | STOP |
| `MISSION_COMPLETE` | ยืนยันเป้าหมายแล้ว (latched) | STOP |
| `SEARCH_TIMEOUT` | ค้นหาครบเวลา (ค่าเริ่ม 300 s) — **ไม่ได้แปลว่าไม่มีเป้าหมาย** | STOP |
| `INCOMPLETE` | ไปต่ออย่างปลอดภัยไม่ได้ (`forward_blocked_turning_not_commissioned`, `turn_clearance_not_established`, `no_admissible_direction`, `visual_unreliable`) | STOP |
| `FAULT` | กล้อง/serial/sensor เสียหรือเก่า (latched) | STOP |
| `EMERGENCY_STOP` | ผู้ใช้กด STOP หรือเอียงเกิน (latched) | STOP |

ไม่มี state `NOT_FOUND` — ระบบไม่อ้างว่าครอบคลุมพื้นที่ทั้งหมด; ทุก latched state ออกได้ด้วย `reset()` + select + start เท่านั้น (ไม่ resume เอง)

## การให้คะแนนทิศ (`DirectionScorer`)

```
score = 1.0·clearance − 0.35·turn_effort − 0.6·repetition − 0.4·uncertainty + U(−w, w)
```

- **clearance** = min(ระยะ, 1500)/1500; **turn_effort** = |มุมที่ต้องหมุน|/180
- **repetition**: `ActionHistory` เก็บทิศที่เลือก 12 ครั้งล่าสุดในกรอบ gyro ระยะสั้น (drift ได้ — ใช้แค่ระยะสั้น) ลดน้ำหนักตามอายุ
- **uncertainty**: อ่านได้ใกล้ขีดสุดของเซนเซอร์ (+0.5), มืด (+0.3)
- **สุ่มแบบจำกัด** `w` = 0.15 (เพิ่มเป็น 0.45 เมื่อแกว่งซ้ำหรืออยู่ใน recovery) จาก RNG ที่ใส่ seed
- **Admissible (ผ่าน/ไม่ผ่าน — คะแนนแทนไม่ได้):** valid, KY-032 ไม่เตือน, ระยะ ≥ 600 mm และ **ทิศข้างเคียงที่วัดได้ต้องไม่มีจุดที่อาจอยู่ในทางกว้างที่ตัวรถจะกวาด** (half-width 170 mm, horizon 550 mm) — `out_of_range` เป็น "ไม่มีหลักฐาน" จึงไม่ admissible

## Safety ที่บังคับในโค้ด (มีเทสต์ + mutation check)

- **ไม่หมุนบนฮาร์ดแวร์โดยค่าเริ่มต้น**: `TurnProfile()` ไม่ commissioned → ไม่มี LEFT/RIGHT เลย (มี guard สองชั้น); ทางหน้าตัน → `INCOMPLETE forward_blocked_turning_not_commissioned`
- เปิดหมุนได้เมื่อมี `TurnProfile(commissioned=True, record_id=...)` เท่านั้น และทุก tick ที่หมุนต้องมี: KY-032 ไม่เตือน, ระยะหน้า ≥ `min_front_mm` (หรือ `out_of_range`), gyro valid; ถ้าไม่ผ่านกลางทาง → อนุญาตแค่ **หมุนย้อนกลับตาม arc ที่เพิ่งกวาดผ่านโดยไม่ชน** แล้ว scan ฝั่งตรงข้าม
- โหมด live ปฏิเสธ `TurnProfile(simulated=True)`
- **ไม่มีการถอยหลังอัตโนมัติ** (REVERSE ไม่ถูกสร้างเลย)
- retreat ก็ต้องผ่าน turn clearance ทุก tick, target ของ retreat ตายเมื่อออกจาก `RECOVERY` หรือเกิด bump, นาฬิกา node ย้อน (reboot) → `FAULT imu_time_reversed`, `reset()` ล้างเป้าหมาย
- `GatewayService` ส่งถึง node ได้แค่ FORWARD — LEFT/RIGHT กลายเป็น STOP เพราะ serial gate v1 (`safety_reference.Gate`, firmware) ยังเป็น forward-only; **ไม่ได้แก้ serial schema, MQTT topic หรือ firmware ใน slice นี้**
- link หลุด (`stale`/`no_telemetry`) → `FAULT` ทันที; sensor invalid อื่น → STOP hold ≤ 500 ms แล้ว `FAULT`; กล้องเก่า > 500 ms → `FAULT`; กล้องรายงาน `low_light` → หยุดรอ ≤ 3 s แล้ว `INCOMPLETE visual_unreliable`; KY-018 มืด → ลดความเร็ว
- IMU: แรงกระแทกแนวนอน > 4 m/s² ขณะเคลื่อนที่ → หยุด + recovery (ค่ายังไม่ calibrate)

## การมองเห็น (`vision.py`, `shared/rover_v1/targets.json`)

- สัญลักษณ์: OpenCV mask ต่อสี (แดงใช้สองช่วง hue กันค่าเฉลี่ยวนรอบ 0) → contour → `ShapeFeatures` → `classify_shape` (สี+รูปผิดคู่ = `unknown`); คะแนนเป็น geometric score ไม่ใช่ความแม่น
- ขวด: `PretrainedBottleDetector` อ่าน output แบบ SSD `[1,1,N,7]` ผ่าน OpenCV DNN — index ของ `bottle` และ `label_offset`, mean/scale/swapRB **ต้องมาจาก label file/manifest ของโมเดลจริง** ไม่มีค่าเดา
- `CombinedDetector` รันทั้งสองบน frame เดียว; IR keymap เลือก `select_bottle` ได้ (optional ไม่ทำให้ keymap เดิมเสีย)
- [Vision Lab](vision-poc/README.md) เคยทดสอบกล้อง CSI และตัวตรวจป้าย OpenCV บน Pi ส่วนโมเดลขวดและการต่อผลกล้องเข้ากับภารกิจจริงยังรอทดสอบ

## Simulator (`sim_world.py`, ติดป้าย simulated)

ต่อยอด `CorridorScene` (1-D) เป็น 2-D โดยใช้ geometry แบบ ray/วงกลมของ legacy sim: กล่องหมุนมุม, วงกลม, ทางแคบ, U-enclosure, สิ่งกีดขวางเคลื่อนที่, ป้ายสัญลักษณ์มีด้านหน้า (มองได้ ±65°), ขวด, ตัวหลอก, การบัง, โซนมืด/ลื่น/เอียง, fault ตามเวลา (ToF timeout, IMU disconnect, serial stale, camera error)

- เซนเซอร์เลียนแบบสัญญา: ToF กรวย 25° (9 rays, noise, > 2000 mm = `out_of_range` invalid), KY-032 100 mm, gyro z + bias + noise, light raw, กล้อง FOV 62.2° ระยะ 1.8 m พร้อมความน่าจะเป็นตรวจพบและ confusion 4%
- node gate จำลอง: FORWARD ถูกปฏิเสธที่ ≤ 350 mm/KY-032; หมุนได้เฉพาะเมื่อเปิด simulated commissioning
- planner ได้แค่ `Observation`, `Detection`, health และเวลา — มีเทสต์ยืนยันว่า `navigation.py` ไม่ import simulator; ground truth ใช้ render/ประเมินผลเท่านั้น

## ทดลองผ่าน runner

```bash
python3 scripts/run-gateway-v1.py --simulate
```

ฉากตัวอย่างใช้สนาม 3.0 × 2.4 เมตร มีสิ่งกีดขวางขวางทางตรงและเป้า `blue_square` อยู่อีกด้าน ผล JSON แสดงสถานะที่เปลี่ยน เวลาจำลอง ระยะหน้า ณ จุดเปลี่ยนสถานะ ตำแหน่งที่ซิมบันทึก และจำนวนครั้งที่ชน เส้นทางนี้ใช้ `World` และ `ReactiveNavigationMission` แบบเดียวกับ benchmark [ตัวเลือกของ runner](gateway-v1.md#ใช้งาน)

วิธีเตรียม Python และคำสั่งทดสอบผ่าน serial จำลองอยู่ใน [คู่มือ Gateway](gateway-v1.md#ใช้งาน) ใช้ preset เพื่อทดสอบการหยุดเมื่อเกิด fault ซ้ำได้บนฉากเดิม

```bash
.local/venv/bin/python scripts/run-gateway-v1.py --simulate --sim-scenario comm_loss --sim-seed 100
.local/venv/bin/python scripts/run-gateway-v1.py --simulate --sim-scenario camera_error --sim-seed 100
.local/venv/bin/python scripts/run-gateway-v1.py --simulate --sim-scenario missing_target --sim-seed 100
```

สำหรับ seed 100 สองคำสั่งแรกจบ `FAULT` ด้วย `STOP` ที่ 4,000 ms ส่วนฉากที่ไม่มีเป้าจบ `SEARCH_TIMEOUT` คำสั่งรายงานผลภารกิจใน JSON ค่า exit 0 หมายถึงซิมรันจบและสร้างรายงาน ให้ดู `state`, `success` และ `incorrect_completion` เพื่อแปลผลภารกิจ

## Benchmark (simulation เท่านั้น)

`python3 scripts/benchmark-navigation.py` — seeds 100–135 (**held-out**: seeds 0–39 ใช้ตอนจูน), 8 ชนิดฉากวนกัน; ผลเต็มใน [rover-v1-navigation-benchmark.json](rover-v1-navigation-benchmark.json)

| ตัวชี้วัด (36 ฉาก) | สนาม 3.2 × 2.4 m | สนาม 4.0 × 3.0 m |
|---|---|---|
| Target discovery success (ทุก frame ที่ยืนยันต้องเป็นเป้าจริง) | **69.4 %** (25/36) | **63.9 %** (23/36) |
| Success ที่ไม่ชนเลย | 69.4 % | 63.9 % |
| Incorrect mission completion | **0 %** | **0 %** |
| Collisions (รถเป็นฝ่ายชน) | 1 | 2 |
| ถูกสิ่งกีดขวางเคลื่อนที่ชนขณะหยุด | 1 | 0 |
| เวลาเฉลี่ยถึงสำเร็จ | 43.8 s | 85.6 s |
| ระยะทางเฉลี่ย | 1.50 m | 3.04 m |
| Recoveries รวม | 63 | 85 |
| Safety interventions รวม | 49 | 45 |
| Search timeout rate | 2.8 % | 8.3 % |
| จบ `INCOMPLETE` | 10 | 10 |

ตามชนิดฉาก (3.2 × 2.4): random 2/5, narrow passage 5/5, enclosure 5/5, distractors 4/5, occluded 4/4, dynamic 2/4, **slip 0/4**, dark patch 3/4 — fault suite: missing target → `SEARCH_TIMEOUT`, wrong targets only → ไม่ complete (`INCOMPLETE`, ไม่ชน), ToF หลุด 300 ms → ภารกิจสำเร็จ, ToF หลุด 3 s → `FAULT sensor_invalid:distance`, serial หลุด → `FAULT comm_stale`, กล้อง → `FAULT camera_error`, IMU → `FAULT sensor_invalid:motion`

**ข้อสังเกตสำคัญ**
- ผลบน seeds จูนสูงกว่า held-out → ตัวเลขข้างบน (held-out หลังแก้ตาม review) เป็นตัวที่ควรอ้าง; จำนวนฉากยังน้อย ช่วงความเชื่อมั่นกว้าง
- แก้ตาม independent review แล้ว success ลดลง (72 → 69 %, 75 → 64 %) เพราะ retreat ต้องผ่าน turn clearance ทุก tick — เลือกความปลอดภัยก่อน
- **รถในซิมเป็นวงกลม** การหมุนในที่จึงแทบไม่ชน → จำนวนชนไม่บอกอะไรเรื่องความปลอดภัยของการหมุนบนแชสซีจริงที่ไม่กลม
- โหมด live: `GatewayService` ยังไม่ส่ง `frame_ms`/`observation_ms` ให้ mission — ความสดฝั่ง live พึ่ง `CameraMonitor` + `observation_from` (มีเทสต์ของมันเอง); การเช็คในตัว mission ทดสอบผ่านซิมเท่านั้น
- **VL53L0X > 2 m = invalid** ตามสัญญา serial และ gate ไม่ยอมเดินเข้า reading ที่ invalid → ในที่โล่งรถเลือกได้เฉพาะทิศที่มีวัตถุภายใน 2 m (สนามใหญ่ใช้เวลานานกว่าและ timeout มากกว่า) — เป็นคำถามเปิด #26
- โซนลื่น: ตรวจ "ติด" ได้และ recovery แต่หนีไม่ออกจึงจบ `INCOMPLETE` อย่างตรงไปตรงมา
- ชนที่เหลือมาจากเซนเซอร์หน้าอย่างเดียวมองข้างไม่เห็น — ตรวจด้วย IMU bump แล้วหยุดทันที (ในซิม)

## เตรียมใช้งานกับรถขับสองล้อ

ใช้ `scripts/run-gateway-v1.py --live-observe` เพื่อเก็บ telemetry จริง และเพิ่ม `--target` เพื่อเทียบผลกล้องกับคำสั่งเสนอของ planner โหมดนี้รันแยกจากเว็บกล้อง ใช้ serial v1 เดิม และเก็บผลลง JSONL ใน Pi โดยไม่ส่งคำสั่งไปมอเตอร์ [ขั้นตอนเก็บข้อมูลและรายการค่าที่ต้องวัด](navigation-calibration-2wd.md)

## ยังไม่มี (pending)

- commissioning การหมุนบนรถจริง (วัด swept envelope, pivot drift, ทิศ gyro, ระยะหยุด) + เปิด turn ใน firmware/`Gate` แบบมี version — ต้องได้รับอนุญาต + ยกล้อ
- ติดตั้ง OpenCV + โมเดล pretrained สำหรับขวด แล้ววัด accuracy/FPS บน Pi จริง
- calibrate ค่าทั้งหมด (`clear_mm`, `stop_mm`, ความเร็ว, bump, KY-018 dark threshold, `corridor_half_width_mm`)
- ทดสอบ navigation กับรถจริง โดยยืนยันการหยุดและการเริ่ม session ใหม่ตามคำสั่งผู้ควบคุมหลัง STOP ก่อนเปิด motion โหมด Gateway จำลองยังจำลองการ arm ใหม่ระหว่างช่วงเดินหน้า
