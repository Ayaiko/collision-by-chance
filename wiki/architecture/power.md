---
id: power
type: architecture
design: proposed
implementation: pending — ยังไม่ได้เลือกแบต/regulator/fuse และยังไม่มีการวัด
sources: [../raw/2026-11-29-rover-architecture.md]
updated: 2026-11-29
---

# สถาปัตยกรรมไฟเลี้ยง

![Power architecture](../../docs/diagrams/power-architecture.png)

```mermaid
flowchart LR
    MB[Motor battery + fuse + cutoff] --> MD[Motor drivers] --> M[TT motors x4]
    PB[Dedicated regulated 5 V supply] --> PI[Raspberry Pi]
    PI -->|CSI| CAM[Camera]
    PI -->|USB data + power where suitable| ESP[ESP32]
    PI --> GS[Gateway sensors]
    ESP --> NS[Node sensors]
    ESP -->|Logic control + compatible common GND| MD
```

## กติกา
- แยกราง: แบตมอเตอร์ (มี fuse + cutoff) ↔ ไฟ 5 V เฉพาะสำหรับ Pi (power bank หรือ regulator แยก เป็นวิธีเริ่มต้นที่ง่ายที่สุด)
- เลือกแบตมอเตอร์จากแรงดันจริงของมอเตอร์/driver และกระแสตอนออกตัว/stall ไม่ใช่ดูแค่ mAh
- **ค่าประมาณ 3,000–4,000 mAh เดิมคิดโดยไม่มี Pi บนรถ → `legacy` ไม่ใช่คำแนะนำแบตทั้งระบบ**
- Pi ต้องได้ไฟ 5 V ตามรุ่นจริงรวมโหลดกล้องและ USB; ตรวจ undervoltage ขณะมีโหลด และตรวจว่ารถแบกแหล่งไฟทั้งสองได้
- ห้ามป้อนรางมอเตอร์ผ่าน Pi/ESP32 หรือราง breadboard; ห้ามต่อ 1S LiPo เข้าขา 3.3 V; หลีกเลี่ยงไฟ USB ชนกับไฟภายนอกของบอร์ด
- อ้างอิง GND ลอจิกให้ถูกเมื่อต่อ driver; แยกสายกลับกระแสสูงของมอเตอร์ออกจากสายสัญญาณ
- driver ต้อง disabled เป็นค่าเริ่มต้นทางฮาร์ดแวร์ระหว่างบูต/รีเซ็ต
- **ห้ามทดสอบมอเตอร์จนกว่าจะตรวจสายและ cutoff แล้ว** — ทดสอบยกล้อลอยก่อนวิ่งบนพื้น

## ยังต้องวัด/ตัดสินใจ
รุ่น Pi และกำลังไฟที่ต้องการ, กระแส stall ของ TT motor, รุ่น driver, แบต/regulator/fuse, น้ำหนักรวมเทียบแรงบิด — ดู [testing T10](../testing.md)
