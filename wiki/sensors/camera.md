---
id: camera
name: Raspberry Pi Camera (CSI)
type: sensor
role: ภาพด้านหน้าสำหรับจำแนกสัญลักษณ์เป้าหมาย
location: pi-gateway
interface: csi
design: proposed
implementation: "gateway/camera/record_wall.py — implemented (rpicam-vid สำหรับ CSI); ยังไม่มี Picamera2 capture service และไม่มีผลทดสอบบันทึกไว้"
sources: [../raw/2026-11-29-rover-architecture.md, ../../gateway/camera/record_wall.py]
updated: 2026-11-29
---

# Raspberry Pi Camera (CSI) + AI

## หน้าที่ในรถ
- จับภาพหน้ารถให้ pipeline OpenCV + CNN ([AI](../ai/vision-pipeline.md))
- ตรวจว่าสัญลักษณ์ตรงกับเป้าหมายที่เลือก (`green_circle` / `red_triangle` / `blue_square`)
- ผลทำให้รถหยุดตรวจซ้ำหรือจบภารกิจ ([navigation](../navigation.md))
- นับเป็น "Camera + AI" แยกจาก 6 โมดูลเซนเซอร์

## การต่อสาย
สายแพ CSI เข้าพอร์ตกล้องของ Pi โดยตรง ([ADR-02](../architecture/decisions.md)) — connector/สายแพขึ้นกับรุ่น Pi, **ปิดไฟก่อนต่อ** ไม่ใช้ ESP32-CAM

## ข้อมูลที่ได้ / MQTT
ภาพอยู่ในเครื่องเท่านั้น (ไม่ส่งผ่าน serial, ไม่สตรีมขึ้น cloud โดยค่าเริ่มต้น)
ผลลัพธ์: `rover/v1/ai/detection` → `frame_id`, `label`, `confidence`, `bbox_xyxy`, `inference_ms`, `fps`, `valid`

## สิ่งที่มีในรีโป
- `gateway/rover_v1/pi_adapters.py` `ReplayCamera`, `FakeCamera`, `CameraMonitor` (no_frame/stale/error) — tested (unit); Picamera2 adapter ยัง pending
- [gateway/camera/record_wall.py](../../gateway/camera/record_wall.py) — อัดคลิปจาก CSI (`rpicam-vid`) หรือ USB (ffmpeg) ใช้เก็บข้อมูลฝึกได้

## ยังต้องยืนยัน
รุ่นกล้อง/สายแพ, Picamera2 บน Pi รุ่นที่ใช้, ตำแหน่ง/มุมติดตั้ง, ความละเอียดและ FPS ที่ใช้จริง
