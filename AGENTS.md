# Collision by Chance — implementation rules

The approved direction is the onboard-Pi autonomous symbol search rover. See `docs/rover-v1-interfaces.md` before changing anything. Existing LAN-MQTT, gesture, voice, hardware bench and web-simulator paths are legacy experiments: preserve their source and regression tests. Do not treat their simulated behavior as physical hardware verification.

## Required workflow

1. Read the repository and current contracts, reproduce any defect, and record the baseline test commands/results. Work on an isolated branch; do not merge or deploy automatically.
2. Use `rover-contract-first` plus installed Superpowers design/planning, TDD, systematic debugging, code review and verification skills. If external skills are absent, use `scripts/install-rover-skills.py` (preview first), or document the blocker. Never install arbitrary skills by wildcard.
3. For every feature, write a narrowly scoped plan identifying producer/consumer, schema/version, units, timestamps, error paths, and acceptance tests. Implement only one coherent vertical slice at a time.
4. Add a failing behavioral/contract test, observe RED for the correct reason, implement the smallest change, observe GREEN, then refactor. Keep existing assertions; do not weaken tests to mask a defect. A bug fix must add a reproducing regression case. If the same bug survives three attempted fixes, stop patching symptoms and revisit the architecture.
5. Hardware access belongs in adapters; domain logic must be runnable without hardware. Inject fake clocks/transports/cameras/sensors. Do not silently substitute simulated readings in live mode. Mock data must be explicitly labelled.
6. `shared/rover_v1/serial.schema.json` is the wire schema; `gateway/rover_v1/serial_contract.py` adds semantic validation. Never change the producer without checking every consumer, fixtures and documentation. Version incompatible changes; maintain legacy `rover/...` topics unchanged. `shared/rover_v1/classes.json` is the proposed class-order contract; check actual exported model metadata.
7. Never enable physical motor outputs by default; do not arm a real rover, flash firmware, or change pins automatically. Firmware must independently gate motors and stop on stale/invalid safety data, expired leases, communication loss and reset. Bench and simulation do not prove physical safety. Real motion needs explicit operator authorization and measured limits.
8. Run `python scripts/check-rover-v1.py` from repo root after each slice. Obtain fresh test/build evidence and review the diff. Report commands, exit codes, failed/skipped checks, hardware tests pending and changes to interfaces. No claim of implementation/verification based only on plans.
9. Keep credentials outside Git. Cloud is observation-only; never add cloud RPC that directly drives motors. Cloud failure must not block local control.
10. Before PR, inspect `git diff --check` and `git status --short`; review scope, test output and failure behavior. No direct main changes or force push. Preserve existing code, hardware calibration and team work.

## Test stages

- Unit/contract/simulator regression: hardware independent.
- Cross-language fixtures: Arduino encoder/decoder must agree with the Python validator; compile for actual board configuration (pending).
- Software integration: serial adapter, camera/mock, mission and MQTT end-to-end (pending).
- Bench and hardware-in-loop: explicit authorization, wheels lifted, independent stop/cutoff, measured stopping distance (pending).

`gateway/rover_v1/safety_reference.py` is a simulation oracle only. It is not a safety-certified controller or an implementation of firmware safety.
