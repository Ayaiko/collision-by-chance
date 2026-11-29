"use strict";

const byId = (id) => document.getElementById(id);
const sampleButtons = [...document.querySelectorAll("[data-sample]")];
const preview = byId("preview");
const boxSvg = byId("box-svg");
const labels = { green_circle: "วงกลมสีเขียว", red_triangle: "สามเหลี่ยมสีแดง", blue_square: "สี่เหลี่ยมสีน้ำเงิน" };
const palette = {
  green: { ink: "#11744d", line: "#51f2a1" },
  red: { ink: "#ad333b", line: "#ff737e" },
  blue: { ink: "#3658b7", line: "#7eaaff" }
};
const allowedTypes = new Set(["image/jpeg", "image/png", "image/webp", "application/octet-stream"]);
let source = { sample: "board", name: "board.jpg" };
let request;

function report(text, mode) {
  const message = byId("message");
  message.className = mode ? "message " + mode : "message";
  if (message.textContent !== text) message.textContent = text;
}

function resetResult() {
  preview.hidden = true;
  preview.removeAttribute("src");
  boxSvg.replaceChildren();
  byId("detections").replaceChildren();
  byId("dimensions").textContent = "";
  byId("count").textContent = "–";
  byId("timing").hidden = true;
  byId("stage-state").hidden = false;
}

function clearView() {
  resetResult();
  byId("filename").textContent = source.name;
  byId("stage-state").textContent = "กำลังประมวลผลภาพ…";
  byId("stage").setAttribute("aria-busy", "true");
  report("กำลังตรวจจับสัญลักษณ์…");
  for (const button of sampleButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.sample === source.sample));
  }
}

function svgElement(tag, attrs) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
  return element;
}

function addBox(box, index, line, width, height) {
  const [left, top, right, bottom] = box;
  const unit = Math.max(width, height) / 720;
  const tagWidth = Math.max(17, String(index).length * 8 + 7) * unit;
  const tagHeight = 16 * unit;
  const x = Math.min(left, width - tagWidth);
  const y = top >= tagHeight ? top - tagHeight : top;
  const frame = svgElement("rect", {
    x: left, y: top, width: right - left, height: bottom - top,
    fill: "none", stroke: line, "stroke-width": 2, "vector-effect": "non-scaling-stroke"
  });
  const tag = svgElement("rect", { x, y, width: tagWidth, height: tagHeight, fill: line });
  const numeral = svgElement("text", {
    x: x + tagWidth / 2, y: y + tagHeight * .77, fill: "#172129", "font-size": 12 * unit,
    "font-weight": 700, "font-family": "system-ui,sans-serif", "text-anchor": "middle"
  });
  numeral.textContent = String(index);
  boxSvg.append(frame, tag, numeral);
}

function addRow(detection, index, ink) {
  const row = document.createElement("li");
  row.className = "detection";
  const id = document.createElement("span");
  id.className = "object-id";
  const shape = document.createElement("i");
  shape.className = "object-shape";
  if (["circle", "triangle"].includes(detection.shape)) shape.classList.add(detection.shape);
  shape.style.setProperty("--mark-color", ink);
  shape.setAttribute("aria-hidden", "true");
  id.append(shape, String(index));
  const name = document.createElement("span");
  name.className = "object-name";
  name.textContent = labels[detection.label] || detection.label;
  const coords = document.createElement("span");
  coords.className = "coords";
  const [x1, y1, x2, y2] = detection.bbox_xyxy;
  coords.title = "พิกัดมุมซ้ายบนและขวาล่าง (พิกเซล)";
  coords.textContent = '(' + x1 + ', ' + y1 + ') – (' + x2 + ', ' + y2 + ')';
  row.append(id, name, coords);
  byId("detections").append(row);
}

function showResult(data) {
  const { width, height, processing_ms, detections } = data;
  boxSvg.replaceChildren();
  byId("detections").replaceChildren();
  if (data.engine_host) {
    byId("engine-host").textContent = data.engine_host;
    byId("engine-host").hidden = false;
  }
  preview.src = data.preview;
  preview.hidden = false;
  byId("stage-state").hidden = true;
  byId("dimensions").textContent = width + " × " + height + " px";
  byId("count").textContent = String(detections.length);
  byId("time").textContent = new Intl.NumberFormat("th", { maximumFractionDigits: 1 }).format(processing_ms) + " ms";
  byId("timing").hidden = false;
  boxSvg.setAttribute("viewBox", "0 0 " + width + " " + height);
  detections.forEach((detection, i) => {
    const colors = palette[detection.color] || { ink: "#56556a", line: "#ecebf7" };
    addBox(detection.bbox_xyxy, i + 1, colors.line, width, height);
    addRow(detection, i + 1, colors.ink);
  });
  if (detections.length) report("พบสัญลักษณ์ " + detections.length + " รายการ", "sr-only");
  else report("ไม่พบสัญลักษณ์เป้าหมายในภาพนี้");
}

function validateFile(file) {
  if (file.size === 0) throw new Error("ไฟล์นี้ว่างเปล่า กรุณาเลือกภาพใหม่");
  if (file.size > 12 * 1024 * 1024) throw new Error("ไฟล์มีขนาดเกิน 12 MiB กรุณาเลือกภาพที่เล็กลง");
  if (file.type && !allowedTypes.has(file.type)) throw new Error("กรุณาเลือกภาพ JPG, PNG หรือ WebP");
}

async function analyze() {
  request?.abort();
  const current = new AbortController();
  request = current;
  clearView();
  try {
    let image = source.file;
    if (!image) {
      const response = await fetch("/samples/" + source.sample + ".jpg", { signal: current.signal });
      if (!response.ok) throw new Error("โหลดภาพตัวอย่างไม่ได้ ลองเลือกภาพอีกครั้ง");
      image = await response.blob();
    }
    validateFile(image);
    const size = document.querySelector("input[name=size]:checked").value;
    const response = await fetch("/api/v1/detect?size=" + size, {
      method: "POST", headers: { "Content-Type": image.type || "application/octet-stream" },
      body: image, signal: current.signal
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.error) throw new Error(data.error || "ตรวจจับภาพไม่ได้ กรุณาลองอีกครั้ง");
    if (current === request) showResult(data);
  } catch (error) {
    if (current !== request) return;
    byId("stage-state").textContent = "ไม่มีภาพผลการตรวจจับ";
    report(error instanceof TypeError ? "เชื่อมต่อบริการตรวจจับไม่ได้ กรุณาลองอีกครั้ง" : error.message, "error");
  } finally {
    if (current === request) byId("stage").setAttribute("aria-busy", "false");
  }
}

function chooseFile(file) {
  if (!file) return;
  source = { file, name: file.name };
  analyze();
}

function startUpload() {
  byId("choose").addEventListener("click", () => byId("file").click());
  byId("file").addEventListener("change", (event) => {
    chooseFile(event.target.files[0]);
    event.target.value = "";
  });
  for (const button of sampleButtons) {
    button.addEventListener("click", () => {
      const sample = button.dataset.sample;
      source = { sample, name: sample + ".jpg" };
      analyze();
    });
  }
  document.querySelectorAll("input[name=size]").forEach((radio) => radio.addEventListener("change", analyze));

  const dropZone = byId("drop-zone");
  let dragDepth = 0;
  for (const name of ["dragenter", "dragover", "dragleave", "drop"]) {
    dropZone.addEventListener(name, (event) => {
      event.preventDefault();
      if (name === "dragenter") dragDepth++;
      if (name === "dragover") event.dataTransfer.dropEffect = "copy";
      if (name === "dragleave") dragDepth = Math.max(0, dragDepth - 1);
      if (name === "drop") {
        dragDepth = 0;
        chooseFile(event.dataTransfer.files[0]);
      }
      dropZone.classList.toggle("is-over", dragDepth > 0);
    });
  }
  analyze();
}

function startCamera() {
  document.title = "กล้องสด | Rover Vision Lab";
  byId("page-title").textContent = "ภาพสดจาก Raspberry Pi";
  byId("page-description").textContent = "ดูภาพจากกล้องและกรอบสัญลักษณ์ที่ OpenCV ตรวจพบ";
  byId("upload-link").removeAttribute("aria-current");
  byId("camera-link").setAttribute("aria-current", "page");
  document.querySelector(".input-panel").hidden = true;
  document.querySelector(".settings-panel").hidden = true;
  document.querySelector(".camera-panel").hidden = false;
  byId("credits-link").hidden = true;
  byId("viewer-heading").textContent = "ภาพจากกล้อง";
  byId("filename").textContent = "กล้อง CSI";
  preview.alt = "ภาพจากกล้อง Raspberry Pi";

  const button = byId("camera-toggle");
  const state = byId("camera-status");
  const stage = byId("stage");
  const placeholder = byId("stage-state");
  let running = false;
  let current;
  let nextFrame;

  function setStatus(text, mode) {
    state.dataset.mode = mode;
    if (state.textContent !== text) state.textContent = text;
  }

  async function poll() {
    const controller = new AbortController();
    current = controller;
    const started = performance.now();
    const timeout = setTimeout(() => controller.abort(), 3500);
    let retryDelay = 1000;
    try {
      const response = await fetch("/api/v1/camera/frame", { signal: controller.signal, cache: "no-store" });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || data.error) throw new Error(data.error || "อ่านภาพจากกล้องไม่ได้");
      const image = new Image();
      image.src = data.preview;
      await image.decode();
      if (!running || current !== controller) return;
      if (controller.signal.aborted) throw new Error("ไม่ได้รับภาพจาก Pi ทันเวลา");
      showResult(data);
      stage.dataset.frameId = data.frame_id;
      stage.setAttribute("aria-busy", "false");
      const simulated = data.source === "simulated";
      byId("filename").textContent = simulated ? "ภาพจำลอง" : "กล้อง CSI";
      setStatus(simulated ? "กำลังแสดงภาพจำลอง" : "กำลังแสดงภาพสด", simulated ? "simulated" : "live");
      retryDelay = Math.max(0, 125 - (performance.now() - started));
    } catch (error) {
      if (!running || current !== controller) return;
      resetResult();
      delete stage.dataset.frameId;
      stage.setAttribute("aria-busy", "false");
      placeholder.textContent = "ไม่มีภาพจากกล้อง";
      report(error.name === "AbortError" || error instanceof TypeError
        ? "ไม่ได้รับภาพจาก Pi กำลังลองเชื่อมต่อใหม่…" : error.message, "error");
      setStatus("กำลังลองเชื่อมต่อใหม่…", "waiting");
    } finally {
      clearTimeout(timeout);
      if (running && current === controller) nextFrame = setTimeout(poll, retryDelay);
    }
  }

  function setRunning(active) {
    running = active;
    button.textContent = active ? "พักภาพสด" : "เริ่มภาพสด";
    if (active) {
      resetResult();
      stage.setAttribute("aria-busy", "true");
      placeholder.textContent = "กำลังรอภาพจากกล้อง…";
      report("กำลังรอภาพจากกล้อง…");
      setStatus("กำลังเชื่อมต่อกล้อง…", "waiting");
      poll();
    } else {
      clearTimeout(nextFrame);
      current?.abort();
      current = null;
      resetResult();
      delete stage.dataset.frameId;
      stage.setAttribute("aria-busy", "false");
      placeholder.textContent = "พักภาพสดแล้ว";
      report("กดเริ่มภาพสดเพื่อดูภาพจากกล้องต่อ");
      setStatus("พักภาพสด", "paused");
    }
  }

  button.addEventListener("click", () => setRunning(!running));
  window.addEventListener("pagehide", () => setRunning(false));
  setRunning(true);
}

byId("overlay").addEventListener("change", (event) => { byId("boxes").hidden = !event.target.checked; });
if (location.pathname === "/camera") startCamera();
else startUpload();
