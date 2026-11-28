# Rover v1 — implementation progress and evidence

ไฟล์นี้บันทึกหลักฐานการรันจริงของแต่ละ slice ตาม [rover-v1-interfaces.md §6](rover-v1-interfaces.md) — คำสั่ง, exit code, จำนวน test และสิ่งที่ยังไม่ได้ตรวจ
ห้ามเขียนว่าผ่านโดยไม่มีผลรันประกอบ ผลจาก mock/sim **ไม่ใช่**หลักฐานฮาร์ดแวร์

Branch: `feat/rover-v1-contracts` (แตกจาก `docs/symbol-search-architecture` @ `8ee271a`, ซึ่งยังไม่ได้ merge เข้า `main`)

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

**ยังไม่ได้ตรวจ:** CI workflow บน GitHub (ยังไม่ได้รัน), Arduino cross-compile, ฮาร์ดแวร์ใด ๆ
