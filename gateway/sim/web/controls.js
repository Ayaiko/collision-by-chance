"use strict";

const $ = (selector) => document.querySelector(selector);
const pad = [...document.querySelectorAll("[data-direction]")];
const switches = [...document.querySelectorAll("[data-scenario]")];
const canvas = $("#map");
const pen = canvas.getContext("2d");
const keys = {ArrowUp: "forward", ArrowDown: "reverse", ArrowLeft: "left", ArrowRight: "right"};
const messages = {
  ready: "พร้อมเริ่มทดสอบ", operator_stop: "ผู้ควบคุมสั่งหยุด", armed: "พร้อมรับคำสั่ง",
  obstacle: "หยุดเพราะเซนเซอร์เห็นสิ่งกีดขวาง", sensor_stale: "หยุดเพราะข้อมูล ToF ขาดช่วง",
  link_timeout: "หยุดเพราะไม่มีคำสั่งต่อเนื่อง", contact: "หยุดเมื่อสัมผัสขอบหรือสิ่งกีดขวาง",
  released: "ปล่อยปุ่มแล้ว รถหยุด", moving: "กำลังเคลื่อนที่",
  stop_before_arming: "หยุดรถก่อนเปลี่ยนโหมด",
  crate_overlaps_rover: "ย้ายรถออกจากตำแหน่งสิ่งกีดขวางก่อน",
};
let lease = null;
let localMode = "STOP";
let held = null;
let seq = 0;
let generation = 0;
let arming = false;
let observedMode = "STOP";
let lastPreview = 0;

function setText(selector, text) {
  if ($(selector).textContent !== text) $(selector).textContent = text;
}

function controls() {
  for (const button of pad) {
    button.disabled = !lease || localMode !== "MANUAL" || $("#cut-link").checked;
    button.dataset.held = (held?.direction === button.dataset.direction).toString();
  }
  $("#manual").disabled = $("#auto").disabled = observedMode !== "STOP" || arming || $("#cut-link").checked;
  $("#manual").setAttribute("aria-pressed", (observedMode === "MANUAL").toString());
  $("#auto").setAttribute("aria-pressed", (observedMode === "AUTO").toString());
}

async function command(data, {pulse = false, keepalive = false} = {}) {
  const response = await fetch("/api/control", {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
    keepalive, signal: keepalive ? undefined : AbortSignal.timeout(pulse ? 220 : 900),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "request_failed");
  return result;
}

function showError(error) {
  $("#error").hidden = !error;
  setText("#error", error ? (messages[error.message] || "ส่งคำสั่งไม่ได้ ตรวจการเชื่อมต่อกับซิม") : "");
}

function clearInput() {
  held = null;
  lease = null;
  localMode = "STOP";
  generation++;
  controls();
}

async function pulse() {
  if (!lease || $("#cut-link").checked) return;
  const sentLease = lease;
  try {
    await command({action: "pulse", lease: sentLease, seq: ++seq,
      direction: held?.direction ?? null}, {pulse: true});
  } catch (error) {
    if (lease === sentLease && error.message === "lease_expired") clearInput();
  }
}

async function arm(mode) {
  if (arming) return;
  const requestGeneration = generation;
  arming = true;
  showError(null);
  controls();
  try {
    const response = await command({action: "arm", mode});
    if (requestGeneration !== generation) return;
    lease = response.lease;
    localMode = mode;
    seq = 0;
    void pulse();
  } catch (error) {
    showError(error);
  } finally {
    arming = false;
    controls();
  }
}

async function stop(action = "stop", keepalive = false) {
  clearInput();
  showError(null);
  try {
    await command({action}, {keepalive});
  } catch (error) {
    showError(error);
  }
}

function hold(source, direction) {
  if (!lease || localMode !== "MANUAL" || $("#cut-link").checked || held) return;
  held = {direction, source};
  controls();
  void pulse();
}

function release(source) {
  if (held?.source !== source) return;
  held = null;
  controls();
  void pulse();
}

for (const button of pad) {
  button.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    button.setPointerCapture(event.pointerId);
    hold(event.pointerId, button.dataset.direction);
  });
  for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) {
    button.addEventListener(name, (event) => release(event.pointerId));
  }
}
window.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    event.preventDefault();
    if (!event.repeat) void stop();
  } else if (keys[event.key] && lease && localMode === "MANUAL") {
    event.preventDefault();
    if (!event.repeat) hold(event.key, keys[event.key]);
  }
});
window.addEventListener("keyup", (event) => release(event.key));
window.addEventListener("blur", () => { if (lease || arming) void stop(); });
document.addEventListener("visibilitychange", () => {
  if (document.hidden && (lease || arming)) void stop("stop", true);
});
window.addEventListener("pagehide", () => { if (lease || arming) void stop("stop", true); });
$("#manual").addEventListener("click", () => arm("MANUAL"));
$("#auto").addEventListener("click", () => arm("AUTO"));
$("#stop").addEventListener("click", () => stop());
$("#reset").addEventListener("click", () => stop("reset"));
$("#cut-link").addEventListener("change", () => {
  held = null;
  controls();
});
for (const checkbox of switches) {
  checkbox.addEventListener("change", async () => {
    checkbox.disabled = true;
    showError(null);
    try {
      await command({action: "scenario", key: checkbox.dataset.scenario, enabled: checkbox.checked});
    } catch (error) {
      showError(error);
    } finally {
      checkbox.disabled = false;
    }
  });
}

function draw(state) {
  const width = canvas.width, height = canvas.height;
  const meter = width / state.box[0];
  pen.clearRect(0, 0, width, height);
  pen.lineWidth = 1;
  pen.strokeStyle = "#2c4054";
  pen.beginPath();
  for (let x = 0.2; x < state.box[0]; x += 0.2) {
    pen.moveTo(x * meter, 0);
    pen.lineTo(x * meter, height);
  }
  for (let y = 0.2; y < state.box[1]; y += 0.2) {
    pen.moveTo(0, y * meter);
    pen.lineTo(width, y * meter);
  }
  pen.stroke();
  if (state.crate) {
    const [x, y, radius] = state.crate.map((coordinate) => coordinate * meter);
    pen.beginPath();
    pen.arc(x, y, radius, 0, Math.PI * 2);
    pen.fillStyle = "#9c5c48";
    pen.fill();
    pen.strokeStyle = "#f0a98c";
    pen.lineWidth = 2;
    pen.stroke();
    pen.textAlign = "center";
    pen.font = "16px system-ui";
    pen.fillStyle = "#fff2ec";
    pen.fillText("สิ่งกีดขวาง", x, y + 6);
  }
  for (const [x, y, radius, kind, color] of state.objects ?? []) {
    const r = radius * meter;
    pen.fillStyle = `rgb(${color.join(",")})`;
    pen.beginPath();
    if (kind === "bottle") pen.arc(x * meter, y * meter, r, 0, Math.PI * 2);
    else pen.rect(x * meter - r, y * meter - r, r * 2, r * 2);
    pen.fill();
  }
  pen.strokeStyle = "#76c2ba";
  pen.lineWidth = 2;
  pen.beginPath();
  for (const [x, y] of state.path) pen.lineTo(x * meter, y * meter);
  pen.lineTo(state.rover[0] * meter, state.rover[1] * meter);
  pen.stroke();
  const [x, y, heading, radius] = state.rover;
  pen.save();
  pen.translate(x * meter, y * meter);
  pen.rotate(heading);
  const r = radius * meter;
  if (state.tof_mm !== null) {
    const ray = r + state.tof_mm * meter / 1000;
    pen.beginPath();
    pen.moveTo(r, 0);
    pen.lineTo(ray, 0);
    pen.strokeStyle = state.ir_blocked || state.tof_mm <= 350 ? "#f28f85" : "#8bdfd5";
    pen.setLineDash([3, 5]);
    pen.stroke();
    pen.setLineDash([]);
  }
  pen.fillStyle = "#8bdfd5";
  pen.beginPath();
  pen.arc(0, 0, r, 0, Math.PI * 2);
  pen.fill();
  pen.fillStyle = "#131a23";
  pen.beginPath();
  pen.moveTo(r * .68, 0);
  pen.lineTo(-r * .25, r * .36);
  pen.lineTo(-r * .25, -r * .36);
  pen.closePath();
  pen.fill();
  pen.restore();
  pen.strokeStyle = "#c0d0de";
  pen.lineWidth = 2;
  pen.strokeRect(16, height - 25, meter, 2);
  pen.font = "14px system-ui";
  pen.textAlign = "left";
  pen.fillStyle = "#c0d0de";
  pen.fillText("1 m", 16, height - 32);
}

async function poll() {
  try {
    const response = await fetch("/api/state", {signal: AbortSignal.timeout(800)});
    if (!response.ok) throw new Error("state_unavailable");
    const state = await response.json();
    observedMode = state.mode;
    $("#mode").dataset.mode = state.mode;
    setText("#mode", state.mode);
    setText("#reason", messages[state.reason] || state.reason);
    setText("#range", state.tof_mm === null ? "ขาดข้อมูล" : `${state.tof_mm.toLocaleString()} มม.`);
    setText("#ir", state.ir_blocked ? "พบวัตถุ" : "โล่ง");
    setText("#contacts", `${state.collisions} ครั้ง`);
    setText("#connection", "เชื่อมต่อกับซิม");
    $("#connection").dataset.offline = "false";
    for (const toggle of switches) {
      if (!toggle.disabled) toggle.checked = state.scenario[toggle.dataset.scenario];
    }
    if (state.objects && Date.now() - lastPreview > 220) {
      lastPreview = Date.now();
      $("#camera-preview").hidden = false;
      $("#camera-image").src = `/api/camera.png?frame=${lastPreview}`;
    }
    draw(state);
    controls();
  } catch {
    $("#connection").dataset.offline = "true";
    setText("#connection", "การเชื่อมต่อกับซิมขาด");
  } finally {
    setTimeout(poll, 90);
  }
}

setInterval(pulse, 100);
void poll();
