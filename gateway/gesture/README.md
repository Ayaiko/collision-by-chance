# [Legacy] สั่งรถในซิมด้วยท่ามือ

> **LEGACY — นอกขอบเขต PoC (2026-11-29).** สถาปัตยกรรมปัจจุบัน ([docs/architecture.md](../../docs/architecture.md)) ตัดการสั่งรถด้วยท่ามือออก และใช้กล้อง CSI + CNN จำแนกสัญลักษณ์แทน เก็บโมดูลนี้ไว้เป็นประวัติ ผลทดสอบด้านล่างเป็นผลในซิมบน Mac เท่านั้น

กล้องส่งเฟรมให้ `camera.py` รัน MediaPipe บนเครื่องเดียวกัน `controller.py` แปลงผลเป็นคำสั่ง Manual ผ่าน HTTP ไปยังซิมบนพอร์ต 8765 ทั้งเว็บและกล้องใช้ Manual lease ของซิมคนละชุด ให้หยุดโหมดที่กำลังใช้อยู่ก่อนเปลี่ยนตัวควบคุม

| ภาพจากกล้อง | คำสั่ง |
|---|---|
| ชี้นิ้วชี้ขึ้นด้วยมือข้างเดียว | เดินหน้าเมื่อเห็นท่าชัดสามเฟรมติด |
| แบมือ | หยุดทันทีเมื่อโมดูลกำลังขับ |
| ไม่มีมือ ท่าอื่น คะแนนต่ำกว่า 0.65 หรือเฟรมอายุเกิน 200 ms | หยุด |
| โปรแกรมหรือภาพจากกล้องค้าง | ซิมเข้า STOP เมื่อ lease ขาด heartbeat ถึง 300 ms |

เมื่อซิมหยุดเพราะเซนเซอร์หรือหมด lease ให้ปล่อยท่าก่อนเริ่มใหม่ โมดูลจะคืนสิทธิ์ให้ผู้ควบคุมคนอื่นตาม lease และใช้คำสั่งหยุดเมื่อกำลังขับด้วยกล้องอยู่

## เปิดบน Raspberry Pi

ใช้ Pi กับระบบ 64 บิตและกล้อง USB ที่ OpenCV เห็นเป็นอุปกรณ์วิดีโอ ใช้ Python 3.13 จาก Debian 13 ได้ [MediaPipe บน Pi และ Linux ARM64](https://developers.google.com/edge/mediapipe/solutions/setup_python)

จากราก repo

```sh
mkdir -p .local
python3 -m venv .local/gesture-venv
.local/gesture-venv/bin/python -m pip install -r gateway/gesture/requirements.txt
curl -fL https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task -o .local/gesture_recognizer.task
python3 gateway/sim/server.py
```

เปิดเทอร์มินัลที่สองบนเครื่องเดียวกันแล้วรัน

```sh
.local/gesture-venv/bin/python gateway/gesture/camera.py --model .local/gesture_recognizer.task --camera 0
```

เปิด [หน้าซิม](http://127.0.0.1:8765) ถ้าเปิดจากเครื่องอื่นให้ใช้ SSH tunnel ตาม [คู่มือซิม](../sim/README.md) ตัวแปลงภาพรอบนี้ใช้ OpenCV สำหรับกล้อง USB ส่วน Raspberry Pi Camera Module แบบสายแพสามารถเพิ่มตัวอ่าน Picamera2 แยกได้

## เพิ่มท่าใหม่

- ถ้าเป็นท่าที่โมเดลรู้จักอยู่แล้ว ให้เพิ่ม label กับทิศทางใน `MOVEMENT` ใน `controller.py` และเพิ่มกรณีทดสอบ ทิศทาง Manual ที่ซิมรองรับมี forward, left, right และ reverse
- ถ้าเป็นท่าใหม่ เช่น ชี้นิ้วไปด้านข้าง ให้เพิ่มตัวจำแนกจาก landmark หรือเปลี่ยนโมเดลให้ส่ง label ใหม่ โดยใช้สัญญาข้อมูลเดิม `(label, confidence)` [รายการท่าที่ MediaPipe รู้จัก](https://developers.google.com/edge/mediapipe/solutions/vision/gesture_recognizer)

รัน unit tests ด้วย `python3 -m unittest discover -s gateway/gesture -v`

ทดสอบบน Mac ด้วยโมเดลจริงและภาพท่ามือตัวอย่างไปยังเซิร์ฟเวอร์ซิมที่เปิดจริง ภาพชี้ขึ้นทำให้รถเดินหน้า ภาพแบมือและภาพว่างทำให้รถหยุด เมื่อหยุดป้อนเฟรม เซิร์ฟเวอร์หยุดรถด้วย watchdog การทดสอบนี้ยังไม่รวม latency ของกล้องหรือการรันบน Pi
