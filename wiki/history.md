---
id: history
type: history
sources: [../docs/environment-report.md, ../gateway/README.md, ../gateway/sim/README.md, ../gateway/gesture/README.md, ../gateway/voice/README.md]
updated: 2026-11-29
---

# ประวัติงานที่ทำแล้ว (verified implementation history)

บันทึกเฉพาะสิ่งที่มีในรีโปและผลที่มีหลักฐาน — ห้ามแก้ผลเดิม เพิ่มได้เมื่อมีหลักฐานใหม่

| Commit | งาน | สถานะ | หลักฐาน | ในแบบใหม่ |
|---|---|---|---|---|
| `1e265b8` | ESP32-C3 bench sketches 01–10, `RoverConfig`, `Verify-Windows.ps1` | `tested` (compile) — ทั้ง 10 ชุดคอมไพล์ผ่านบน Mac (Arduino CLI 1.6.0, ESP32 core 4.0.0, FQBN esp32c3 CDC on boot); **ยังไม่ได้รันบนบอร์ดจริง, ยังไม่ได้ทดสอบเซนเซอร์จริง, ยังไม่ได้รัน PowerShell บน Windows** | [environment-report](../docs/environment-report.md) | 01–08 ใช้ต่อเป็น bench test; 09 Wi-Fi และ 10 MQTT เป็น **legacy** |
| `1e265b8` | Pi gateway: `install-broker.py`, `roverctl.py` | `tested` (mock) — บน Pi Debian 13 arm64, Mosquitto 2.0.21, Paho 2.1.0 กับ client ESP32 จำลอง: `ping`/`stop` ได้ `ack_bench_only`, ACL ปฏิเสธ Pi เขียน telemetry, `auto-preview` หยุดถูกกรณี, ไม่มีคำตอบ → exit 2 | environment-report | broker ใช้ต่อได้ต้องปรับ ACL/topic/loopback; สัญญา topic เป็น **legacy** |
| `32590af` | ซิมรถบนเว็บ Manual/Auto + unit tests | `tested` (sim) — Auto หยุดที่ ToF 335 mm ชน 0, ตัด heartbeat → STOP | [sim README](../gateway/sim/README.md) | legacy prototype; แนวคิด lease/watchdog ใช้ต่อ |
| `ecf7d75` | สั่งซิมด้วยท่ามือ (MediaPipe) | `tested` (sim บน Mac, ภาพตัวอย่าง) — ยังไม่วัด latency กล้องหรือรันบน Pi | [gesture README](../gateway/gesture/README.md) | **legacy — นอกขอบเขต** (hand-gesture control) |
| `551fbe9` | เสียงไทย → ขวดแดงในซิม (whisper.cpp + color vision) | `tested` (sim บน Mac, เสียงสังเคราะห์) — 5/5 ถึงเป้า, ค่ากลาง 0.87 s | [voice README](../gateway/voice/README.md) | **legacy — นอกขอบเขต** |
| `81a3e33` | `gateway/camera/record_wall.py` อัดวิดีโอกล้องหน้า (CSI/USB) | `implemented` — ไม่มีผลทดสอบบันทึกในรีโป | [record_wall.py](../gateway/camera/record_wall.py) | ใช้เก็บ dataset ได้ |
| `8ee271a` | สถาปัตยกรรม Autonomous Symbol Search Rover + wiki + diagrams | `proposed` (เอกสาร) | [raw](raw/2026-11-29-rover-architecture.md) | แบบปัจจุบัน |
| `d62cb78` | overlay interface kit v1 + ติดตั้ง Superpowers 12 skills (pinned `22f0b46`) | `tested` (unit) — contract 40 + legacy 14 ผ่าน; skill ตรงกับ source ทุกไฟล์ | [progress §0](../docs/rover-v1-progress.md) | สัญญา v1 |
| `98286c5` | golden fixtures, Pi serial bridge, C++ node codec | `tested` (unit + native C++) | [progress §1](../docs/rover-v1-progress.md) | v1 |
| `7d217b5` | Pi adapters BMP280/IR/camera + mocks | `tested` (unit, driver จำลอง) | [progress §2](../docs/rover-v1-progress.md) | v1 |
| `62f92f6` | model manifest check, mission state machine, navigator, corridor sim, command owner | `tested` (unit + sim) | [progress §3–4](../docs/rover-v1-progress.md) | v1 |
| `b50cfd6` | rover/v1 MQTT mapping + bounded cloud sync | `tested` (unit) | [progress §5](../docs/rover-v1-progress.md) | v1 |
| `1ada38f` | node SafetyController (C++17) | `tested` (native C++, fake motor, mutation-checked) | [progress §6](../docs/rover-v1-progress.md) | v1 |
| `a129656` | ThingsBoard provisioning script + HTTP sender | `tested` (HTTP จำลอง) + ผู้ใช้รันกับ thingsboard.cloud: สร้าง 2 device, smoke telemetry (simulated) accepted (2026-11-29) | [thingsboard-setup](../docs/thingsboard-setup.md) | v1 |

**ยังไม่มีเลย:** ผลจากเซนเซอร์จริง, การขับมอเตอร์, การรัน serial bridge กับพอร์ตจริง, การ cross-compile ESP32, การฝึกโมเดล/accuracy/FPS, การส่งข้อมูลเซนเซอร์จริงถึง ThingsBoard (มีแค่ smoke telemetry จำลอง), ผลแบต, การผ่าน safety ของมอเตอร์บนรถ
