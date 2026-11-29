# Plan: reactive navigation for unstructured search (slice 4b)

**Date:** 2026-11-29 · **Branch:** `feat/rover-v1-navigation` · **Base:** `c8517fb`

## Requirement correction

The rover searches an **unknown, unstructured, bounded, flat indoor area** with randomly placed obstacles and visual targets. It is not a maze robot: no corridors, junctions, grid, known paths, known target positions, ArUco markers, absolute localisation or simulator ground truth. DFS/Trémaux and SLAM are out of scope; the design keeps a seam (`Observation`, `NavigationDecision`) for later mapping.

## Producer → consumer

| Boundary | Producer | Consumer | Type / units | Invalid / timeout |
|---|---|---|---|---|
| Sensor observation | serial bridge → `observation_from` (or `sim_world`, labelled simulated) | `ReactiveNavigationMission.step` | `Observation`: distance mm (VL53L0X, forward only), gyro rad/s, roll/pitch °, light raw ADC, KY-032 bool | invalid = null + reason; `out_of_range` distance = no clearance evidence (not clear); comm reasons `stale`/`no_telemetry` → FAULT; other invalid → STOP hold, FAULT after grace |
| Vision observation | detector (OpenCV symbols / pretrained bottle detector) | mission | `Detection` per frame, `frame_ms` Pi monotonic capture time, `camera_health` | stale frame → FAULT; `low_light` health → hold then INCOMPLETE |
| Navigation decision | mission | log / MQTT `mission/status` reason | `NavigationDecision` (state, chosen relative heading °, scores) | — |
| Motion intent | mission | `CommandOwner` (single owner) | `MotionIntent` STOP/FORWARD/LEFT/RIGHT, speed % | LEFT/RIGHT only when `TurnProfile.commissioned`; never REVERSE |
| Applied motor status | ESP32 | bridge | serial `status` | unchanged |

Clocks: mission uses the Pi monotonic clock (`clock_ms`). Yaw is integrated from gyro z using **node** `sample_ms` deltas within one boot (never compared with Pi time). Gyro sign is configuration (`gyro_sign`), pending mounting check.

## Safety decisions

- Physical turning is **disabled by default** (`TurnProfile()` = not commissioned). The forward VL53L0X cannot see side/rear clearance. Turning is permitted only with a commissioning record (measured swept radius, pivot drift, stopping) — absent today, so live behaviour is: forward until blocked, then `INCOMPLETE`.
- `safety_reference.Gate` and the firmware stay forward-only. `CommandOwner` keeps refusing LEFT/RIGHT. No serial schema, MQTT topic or firmware change in this slice.
- No reversing at all. Safety checks run before scoring every tick; scoring never overrides them.
- Operator STOP / excessive tilt → `EMERGENCY_STOP` (latched). Sensor/comm/camera failure → `FAULT` (latched). Re-start needs reset + select + start.
- Never `NOT_FOUND`: exhaustion ends as `SEARCH_TIMEOUT` or `INCOMPLETE`.

## Simulation

`gateway/rover_v1/sim_world.py` generalises the 1-D `CorridorScene` to 2-D (same `observation/detections/apply` shape) using the legacy sim's ray/circle geometry. Seeded scenarios: oriented rectangles, circles, narrow passages, enclosures, distractors, occlusion, low light, slip (stuck) zones, sensor/comm/camera faults, a moving obstacle. The world emits only sensor-equivalent observations; ground truth is used for rendering and the evaluator only. A simulated node gate mirrors firmware (forward refused at ≤ 350 mm / KY-032), and turning in simulation uses an explicitly simulated commissioning profile.

## Acceptance tests

Unit: scoring (clearance, turn effort, repetition, uncertainty, bounded randomness, admissibility), yaw integration, state machine (arming, scan, select, turn, move, obstacle stop, recovery, verify, complete, timeout, incomplete, fault, emergency stop, low light). Integration: closed loop with the world (clear, random obstacles, blocked forward, alternative heading, unsafe turn rejected, repetition, stuck recovery, wrong target, correct target, missing target, timeout, sensor/serial failure); `GatewayService` with the reactive mission and simulated node stays forward-only. Contract: `targets.json` vs `classes.json`; mission never imports the world. Benchmark ≥ 30 seeds: success, incorrect completion, collisions, time, distance, recoveries, safety interventions, timeout rate — simulation only.
