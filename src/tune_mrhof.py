"""Bounded MRHOF threshold selection (baseline B2, tuned MRHOF).

Procedure (declared in docs/evaluation_plan.md before it was run):
  grid       MRHOF hysteresis in {0.5, 1.0, 1.5}; nothing else changes
             (EWMA, probing, 10 s evaluation, traffic, failure handling).
  seeds      DEVELOPMENT seeds 42-71 only. The script refuses other seeds.
  metric     primary development metric: fixed-cohort (target 17 + initial
             subtree) event-window [20, 180) s alarm miss rate, single-link,
             60 s readings, averaged over seeds with eligible alarms.
  selection  lowest mean miss rate; exact ties -> fewer mean parent switches.
The chosen value is then written by hand into
routing_baselines.MRHOF_TUNED_HYSTERESIS and frozen.

Usage:  python src/tune_mrhof.py
"""

from __future__ import annotations

import os
import sys

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import scenarios as scn
import sim
from event_metric import initial_subtree, window_alarms
from routing_baselines import MRHOF_TUNING_GRID, mrhof_with_threshold
from traffic import FLOOD_LEAD_TIME_S

DEV_SEEDS = list(range(42, 72))
SCENARIO = "single-link"
ROUTINE = 60.0
TARGET = 17


def evaluate(h: float) -> dict:
    name = f"_tune_h{h:g}"
    sim.METHODS[name] = mrhof_with_threshold(h)
    cfg = scn.preset(SCENARIO, target=TARGET)
    start, end = scn.flood_window(cfg, FLOOD_LEAD_TIME_S)
    rates, switches = [], []
    try:
        for seed in DEV_SEEDS:
            r = sim.run(seed=seed, scenario=cfg, method=name, routine_interval_s=ROUTINE)
            switches.append(r.total_switches)
            cohort = initial_subtree(r.initial_parent, TARGET)
            a = window_alarms(r, cohort, start, end)
            if a:
                rates.append(sum(a.values()) / len(a))
    finally:
        del sim.METHODS[name]
    return {"h": h, "miss": sum(rates) / len(rates), "n": len(rates),
            "switches": sum(switches) / len(switches)}


def main():
    if len(sys.argv) > 1:
        sys.exit("tune_mrhof.py takes no arguments: it only ever uses development seeds 42-71.")
    print(f"MRHOF threshold sweep on development seeds {DEV_SEEDS[0]}-{DEV_SEEDS[-1]}, "
          f"{SCENARIO}, routine {ROUTINE:g} s, fixed-cohort event window")
    results = [evaluate(h) for h in MRHOF_TUNING_GRID]
    print(f"\n{'threshold':>9} {'mean miss %':>12} {'seeds':>6} {'switches/run':>13}")
    for r in results:
        print(f"{r['h']:>9g} {100 * r['miss']:>12.3f} {r['n']:>6} {r['switches']:>13.1f}")
    best = min(results, key=lambda r: (round(r["miss"], 12), r["switches"]))
    print(f"\nSELECTED threshold = {best['h']:g}  "
          f"(lowest mean miss; ties broken by fewer switches)")
    print("Write this value into routing_baselines.MRHOF_TUNED_HYSTERESIS and do not change it again.")


if __name__ == "__main__":
    main()
