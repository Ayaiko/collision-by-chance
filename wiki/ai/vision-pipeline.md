---
id: vision-pipeline
type: ai
design: proposed
implementation: "tested: ตรวจไฟล์ด้วย OpenCV และ MobileNetV2 และแสดงผล OpenCV จากกล้อง CSI สดบน Pi 5; mission integration ยัง pending"
sources: [../raw/2026-11-29-rover-architecture.md, ../../gateway/camera/record_wall.py, ../../docs/vision-poc/README.md]
updated: 2026-11-29
---

# AI: Hybrid OpenCV + Lightweight CNN

บน Pi 5 ทดสอบตรวจป้ายจากไฟล์ด้วย OpenCV และ MobileNetV2 และแสดงกรอบ OpenCV จากกล้อง CSI สดผ่านเว็บแล้ว ส่วน CNN 64×64 และการต่อผลเข้าภารกิจด้านล่างเป็น **proposed** [ผลเทียบจากภาพจริงและภาพสังเคราะห์](../../docs/vision-poc/README.md)

## Pipeline

![AI pipeline](../../docs/diagrams/ai-pipeline.png)

```mermaid
flowchart LR
    A[CSI camera frames] --> B[Picamera2 capture]
    B --> C[OpenCV ROI / color / contour]
    C --> D[Crop + resize 64x64 RGB]
    D --> E[Lightweight CNN]
    E --> F[Target match + confidence + multi-frame confirm]
    F -->|valid detection| G[MQTT rover/ai/detection]
    G --> H[Mission manager]
    H --> I[Stop / recheck / continue]
```

| ขั้น | เกณฑ์รายวิชา | รายละเอียด |
|---|---|---|
| OpenCV ROI | 7.1 | HSV/color mask, contour, ROI — เก็บ candidate กว้างพอให้รวมตัวลวง **ห้ามตัดสินคลาสจากสีอย่างเดียว** หลาย ROI ต่อเฟรมได้; ROI ที่พลาด = ล้มเหลวทั้งระบบ |
| CNN | 7.2 (candidate) | 4 คลาส + เส้นทาง reject สำหรับ confidence ต่ำ; รันเป็น process บน Pi สื่อสารผ่าน MQTT (HTTP local เป็น optional) |

ต้องยืนยันกับผู้สอนว่าเกณฑ์ 7.2 บังคับให้ใช้ AI service ภายนอกหรือไม่ — ถ้าใช่ ให้เพิ่มขั้นตรวจผ่าน vision API แบบไม่บล็อก และห้ามสั่งมอเตอร์โดยตรง

## คลาส
`0 green_circle` · `1 red_triangle` · `2 blue_square` · `3 unknown` — ID เป็นสัญญาที่เสนอ ต้องตรงกับโมเดลที่ฝึกจริง
`unknown` คือคลาสสำหรับตัวอย่าง negative ที่เก็บมา **ไม่ได้รับประกันว่าจับภาพนอกการกระจายข้อมูลได้ทั้งหมด** ต้อง reject ผลที่ confidence ต่ำ/ไม่ valid ได้ด้วย

## โมเดลที่เสนอ
- input 64×64×3 → Conv2D 16 → pool → Conv2D 32 → pool → Conv2D 64 → global average pooling → dense 32 → dense 4
- ~25,796 พารามิเตอร์ที่ฝึกได้ (conv/dense มี bias, ไม่มี normalization ที่ฝึกได้) — ตรวจเลขแล้วตรงเมื่อใช้ kernel 3×3 (เอกสารต้นทางไม่ได้ระบุขนาด kernel): 448 + 4,640 + 18,496 + 2,080 + 132 = 25,796
- น้ำหนัก FP32 ~103 KB, INT8 ~26 KB (ก่อนรวม runtime/activation/overhead)
- export TFLite/LiteRT, เทียบ FP32 กับ INT8 ถ้ามีเวลา; **runtime และ FPS ต้องวัดบน Pi จริง**
- YOLO Nano เป็นตัวเปรียบเทียบ/fallback ไม่ใช่โมเดลที่สองที่บังคับ
- ฝึกบน laptop (`training/`)

## ข้อมูล (เป้าหมายการวางแผน)
- ~100 ภาพต้นฉบับต่อคลาสเป้าหมาย + negative ≥ 50 ภาพ
- มุมกล้องจริง ระยะ แสงต่างกัน พื้นหลังจริง
- ตัวลวง: สีเดียวกันแต่รูปผิด และรูปเดียวกันแต่สีผิด
- แบ่ง train/val/test ตาม scene/session **ก่อน** augment; test บนภาพที่ไม่เคยเห็น ไม่ใช่สำเนา augment ของภาพ train

## การตัดสินใจ
- เลือกคลาสเป้าหมายด้วยรีโมต IR → CNN ทำนาย → ยอมรับเฉพาะผล valid, confidence พอ, ตรงเป้าหมาย, **ต่อเนื่องหลายเฟรม**
- threshold และหน้าต่างยืนยันต้อง calibrate จาก validation data (ยังไม่มีค่า)
- หยุดอย่างปลอดภัยเพื่อตรวจซ้ำ แล้วจึงรายงานสำเร็จ; ผลไม่ตรง/ไม่แน่ใจต้องไม่จบภารกิจ
- กล้อง/โมเดลล้มระหว่างค้นหา → safe hold/failure

## การประเมิน (เกณฑ์ 9.1/9.2)
เทียบ OpenCV-only baseline กับ hybrid CNN บน held-out scenes เดียวกัน:
ROI recall, precision/recall/accuracy end-to-end, false positive, confusion matrix, FPS และ latency บน Pi, (optional) RAM/CPU/ขนาดโมเดล, ตัวอย่างสำเร็จ/ล้มเหลว, อัตราสำเร็จภารกิจจริง
**confidence ของโมเดลไม่ใช่ accuracy ที่วัดได้**

## สิ่งที่มีในรีโป
| ของ | สถานะ | ใช้ต่อได้ไหม |
|---|---|---|
| [gateway/camera/record_wall.py](../../gateway/camera/record_wall.py) | `implemented` (รองรับ CSI ผ่าน `rpicam-vid` และ USB ผ่าน ffmpeg) ยังไม่มีผลทดสอบบันทึกไว้ | ใช้อัดวิดีโอเก็บ dataset ได้ |
| `gateway/voice/vision.py` (หาขวดแดงจากพิกเซลในซิม) | `legacy` — `tested` (sim) | แนวคิด color mask ใช้อ้างอิงได้ แต่ผูกกับฉากจำลอง |
| `gateway/gesture/` (MediaPipe hand gesture) | `legacy` — นอกขอบเขต | ไม่ใช้ |
