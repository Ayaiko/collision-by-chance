#!/usr/bin/env python3
"""Seeded SIMULATION benchmark of the reactive navigation mission (not hardware evidence).

  python3 scripts/benchmark-navigation.py                    # 36 held-out seeds x 2 arenas + fault suite
  python3 scripts/benchmark-navigation.py --seeds 50 --json out.json

Seeds 0-39 were used while tuning; the default report uses seeds 100+ (held out).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gateway.rover_v1.sim_world import FAULT_KINDS, SOLVABLE_KINDS, generate, run_episode, summarize  # noqa: E402

ARENAS = {"3.2x2.4m": (3200, 2400), "4.0x3.0m": (4000, 3000)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seeds", type=int, default=36)
    p.add_argument("--first-seed", type=int, default=100)
    p.add_argument("--json", type=Path, help="write full results (incl. paths) to this file")
    a = p.parse_args()
    report, full = {"simulated": True, "note": "simulation only; physical navigation not verified"}, {}
    for name, (w, h) in ARENAS.items():
        res = [run_episode(generate(a.first_seed + i, SOLVABLE_KINDS[i % len(SOLVABLE_KINDS)], w, h))
               for i in range(a.seeds)]
        report[name] = summarize(res)
        report[name]["by_kind"] = {k: f"{sum(r.success for r in res if r.scenario.startswith(k + '-'))}/"
                                      f"{sum(r.scenario.startswith(k + '-') for r in res)}" for k in SOLVABLE_KINDS}
        full[name] = [r.__dict__ for r in res]
    faults = [run_episode(generate(a.first_seed + i, k, 3200, 2400)) for i, k in enumerate(FAULT_KINDS)]
    report["fault_suite"] = {r.scenario: {"state": r.state, "reason": r.reason, "collisions": r.collisions,
                                          "incorrect_completion": r.incorrect_completion} for r in faults}
    full["fault_suite"] = [r.__dict__ for r in faults]
    print(json.dumps(report, indent=2))
    if a.json:
        a.json.write_text(json.dumps(full, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
