---
name: rover-contract-first
description: Use when designing, implementing, reviewing, integrating or debugging the Collision by Chance ESP32/Pi rover, especially sensor adapters, serial, AI, MQTT and safety behavior.
---

# Rover contract-first workflow

Read `AGENTS.md` and `docs/rover-v1-interfaces.md` first. Inspect actual source and tests, not just the wiki. Record the current commit and baseline results. Use the pinned Superpowers skills where installed.

## Design gate
- Name the producer, consumer, type, units, version, invalid/null behavior, and ownership of each boundary. Record lifecycle and timeout semantics using the correct local monotonic clock.
- Use dependency injection and distinct mock/real adapters. Keep domain logic independent of drivers and network. Do not add a second motion-command path.
- Preserve legacy experiments and old topic formats; use v1 contracts only for new implementation. Update the schema, fixtures and both languages in the same change if the wire format changes.
- Design safety tests before coding. New sessions require explicit arm, recent valid sensor samples and acknowledgment. Duplicate commands never renew leases; malformed frames and faults fail closed. Cloud or AI cannot override ESP32 safety.

## Implementation gate
- Write a targeted failing test and see the intended failure. Implement a minimal change; retest; refactor only with tests green. Reproduce failures before fixing. Trace at each boundary before changing unrelated modules.
- Do not invent GPIO mappings, hardware evidence, model accuracy or FPS. Never use mock input as a silent live fallback. Keep motors disabled until approved bench tests.
- Run `python scripts/check-rover-v1.py`; use additional real build/integration commands appropriate to changed code. Review fresh logs and diff; explicitly list skipped checks. Tests passing only at Python layer does not prove the C++ or physical interface.
- Use a separate branch/PR, no automatic merge. Keep changes small, review independently, and leave evidence for the next agent.
