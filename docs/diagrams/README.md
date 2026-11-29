# Diagrams

ไฟล์ `.mmd` คือ source (Mermaid) และ `.png` คือภาพที่ render แล้วสำหรับ README/slide — แก้ที่ `.mmd` แล้ว render ใหม่ทุกครั้ง

| ภาพ | เนื้อหา | ที่มา |
|---|---|---|
| [system-overview.png](system-overview.png) | ภาพรวมสถาปัตยกรรมแบบอ่านง่าย | สรุปจาก [architecture.md §3](../architecture.md) |
| [system-architecture.png](system-architecture.png) | แผนภาพเต็มตามเอกสารสถาปัตยกรรม | [architecture.md §3](../architecture.md) |
| [mqtt-data-flow.png](mqtt-data-flow.png) | publisher → topic → subscriber → ThingsBoard | [mqtt-contract.md](../mqtt-contract.md) |
| [power-architecture.png](power-architecture.png) | รางไฟมอเตอร์แยกจากไฟ Pi | [architecture.md §4.3](../architecture.md) |
| [ai-pipeline.png](ai-pipeline.png) | CSI → OpenCV ROI → CNN → MQTT → mission | [architecture.md §6](../architecture.md) |
| [mission-state-machine.png](mission-state-machine.png) | state machine ภารกิจ (แบบเดิม มี SCAN/BACKTRACK — ถูกแทนด้วย navigation v1b) | [architecture.md §7](../architecture.md) |
| [navigation-state-machine.mmd](navigation-state-machine.mmd) | reactive navigation v1b (15 states) — PNG ยังไม่ render | [navigation-v1.md](../navigation-v1.md) |

ทุกภาพเป็น **แบบที่เสนอ (proposed)** ไม่ใช่ภาพของระบบที่ประกอบเสร็จแล้ว

## Render ใหม่

ใช้ [mermaid-cli](https://github.com/mermaid-js/mermaid-cli) (ต้องมี Chrome/Chromium):

```sh
npx -y @mermaid-js/mermaid-cli@11.4.2 -i docs/diagrams/system-overview.mmd -o docs/diagrams/system-overview.png -b white -s 2
```

ถ้าไม่ต้องการให้ puppeteer ดาวน์โหลด Chromium ให้ตั้ง `PUPPETEER_SKIP_DOWNLOAD=1` แล้วส่ง `-p puppeteer.json` ที่ระบุ `executablePath` ของ Chrome ในเครื่อง
