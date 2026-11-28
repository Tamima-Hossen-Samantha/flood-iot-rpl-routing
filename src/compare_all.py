"""Run every scenario x every method, collect numbers, print a comparison table.

Usage:
    python src\compare_all.py

Runs:
    stable         x (mrhof, predictive)
    single-link    x (mrhof, predictive)
    all-links      x (mrhof, predictive)
    sensor-death   x (mrhof, predictive)

At the end: a comparison table saved to data\comparison_table.csv and printed.
"""

import csv
import importlib
import os
import sys
import time

# Make sure src modules are reachable
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import scenarios  # we'll mutate scenarios.SCENARIO between runs
import sim

PROJECT_ROOT = os.path.dirname(SRC_DIR)
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
OUT_CSV = os.path.join(DATA_DIR, "comparison_table.csv")

SCENARIOS = ["stable", "single-link", "all-links", "sensor-death"]
METHODS = ["mrhof", "predictive"]


def capture_run(scenario: str, method: str) -> dict:
    """Run one simulation. Returns a dict of key metrics by monkey-patching the
    report step: we re-import sim fresh so stats reset, then intercept the stats
    before they print."""
    # Set the scenario
    scenarios.SCENARIO = scenario

    # Reload sim so simpy env + modules are fresh
    importlib.reload(sim)

    # Capture stdout to suppress the normal report during the sweep
    import io
    import contextlib
    buf = io.StringIO()

    # We also need to grab the internal stats. The cleanest way: patch sim.run
    # to return what we need. Since sim.run() builds env + traffic + router,
    # we re-implement the capture inline here.
    # Simpler path: just run sim.run(), then read the CSV it wrote.
    with contextlib.redirect_stdout(buf):
        sim.run(publish_to_mqtt=False, method=method)

    # Load the message CSV it just wrote
    tag = f"{scenario}_{method}_seed{sim.SEED}"
    msg_path = os.path.join(DATA_DIR, f"{tag}_messages.csv")
    switch_path = os.path.join(DATA_DIR, f"{tag}_switches.csv")

    routine_gen = routine_del = routine_drop = 0
    alarm_gen = alarm_on = alarm_late = alarm_lost = 0

    with open(msg_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["msg_type"] == "routine":
                routine_gen += 1
                if row["status"] == "delivered":
                    routine_del += 1
                else:
                    routine_drop += 1
            else:
                alarm_gen += 1
                if row["status"] == "on_time":
                    alarm_on += 1
                elif row["status"] == "late":
                    alarm_late += 1
                else:
                    alarm_lost += 1

    # Count switches
    with open(switch_path, newline="", encoding="utf-8") as f:
        switch_count = sum(1 for _ in csv.DictReader(f))

    miss = (alarm_late + alarm_lost) / alarm_gen if alarm_gen else 0.0
    routine_delivery = routine_del / routine_gen if routine_gen else 0.0

    return {
        "scenario": scenario,
        "method": method,
        "routine_generated": routine_gen,
        "routine_delivered": routine_del,
        "routine_delivery_pct": routine_delivery * 100,
        "alarm_generated": alarm_gen,
        "alarm_on_time": alarm_on,
        "alarm_late": alarm_late,
        "alarm_lost": alarm_lost,
        "alarm_miss_pct": miss * 100,
        "parent_switches": switch_count,
    }


def main():
    results = []
    print("Running all combinations (this takes about 1 minute)...\n")

    for scenario in SCENARIOS:
        for method in METHODS:
            print(f"  Running {scenario:15s} x {method:10s} ...", end=" ", flush=True)
            start = time.time()
            r = capture_run(scenario, method)
            print(f"done in {time.time() - start:.1f}s "
                  f"(alarm miss {r['alarm_miss_pct']:.1f}%)")
            results.append(r)

    # Write CSV
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader()
        w.writerows(results)

    # Print pretty table
    print("\n" + "=" * 92)
    print("COMPARISON TABLE — MRHOF vs Predictive  (seed 42, 300 s each)")
    print("=" * 92)
    print(f"{'Scenario':<15} {'Method':<12} "
          f"{'Routine OK':>12} {'Alarm OK':>10} {'Late':>6} {'Lost':>6} "
          f"{'Miss %':>8} {'Switches':>10}")
    print("-" * 92)
    for r in results:
        print(f"{r['scenario']:<15} {r['method']:<12} "
              f"{r['routine_delivery_pct']:>11.1f}% "
              f"{r['alarm_on_time']:>10} "
              f"{r['alarm_late']:>6} {r['alarm_lost']:>6} "
              f"{r['alarm_miss_pct']:>7.1f}% "
              f"{r['parent_switches']:>10}")
    print("=" * 92)

    # Side-by-side comparison summary
    print("\n" + "=" * 70)
    print("SIDE BY SIDE — alarm deadline-miss ratio")
    print("=" * 70)
    print(f"{'Scenario':<15} {'MRHOF':>10} {'Predictive':>12} "
          f"{'Delta':>8} {'Winner':>12}")
    print("-" * 70)
    for scenario in SCENARIOS:
        m = next(r for r in results if r["scenario"] == scenario and r["method"] == "mrhof")
        p = next(r for r in results if r["scenario"] == scenario and r["method"] == "predictive")
        delta = p["alarm_miss_pct"] - m["alarm_miss_pct"]
        if delta < -0.5:
            winner = "Predictive"
        elif delta > 0.5:
            winner = "MRHOF"
        else:
            winner = "tie"
        print(f"{scenario:<15} {m['alarm_miss_pct']:>9.1f}% "
              f"{p['alarm_miss_pct']:>11.1f}% "
              f"{delta:>+7.1f}% {winner:>12}")
    print("=" * 70)
    print(f"\nFull data saved to: {OUT_CSV}")


if __name__ == "__main__":
    main()