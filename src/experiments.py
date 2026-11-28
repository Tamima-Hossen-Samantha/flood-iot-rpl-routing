"""Step 10: multi-seed experiment runner.

Runs every (scenario x method x seed) combination, aggregates results,
computes paired statistics, saves CSVs, and generates a comparison chart.

Output:
  data/experiments/raw_results.csv      — one row per run
  data/experiments/summary.csv          — per (scenario, method) mean +/- 95% CI
  data/experiments/paired_comparisons.csv  — paired t-test per scenario
  data/experiments/alarm_miss_comparison.png  — bar chart with error bars
"""

import csv
import importlib
import io
import contextlib
import os
import sys
import time
from collections import defaultdict
from statistics import mean, stdev

import networkx as _nx
from network import make_network as _mk

def _repair_needed(seed: int) -> bool:
    """Was network repair needed for this seed? Check by rebuilding a fresh
    network and seeing if the raw random placement produced an unconnected graph.
    This is a diagnostic only — the real make_network() always returns connected."""
    # Can't easily check without duplicating logic. Simpler: just note that
    # ALL seeds go through the same rule; we don't need to track individual
    # repairs for the paper. Document the policy, don't track per-seed.
    return False

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import config
import scenarios
import sim
import matplotlib.pyplot as plt
import numpy as np

PROJECT_ROOT = os.path.dirname(SRC_DIR)
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
EXPERIMENTS_DIR = os.path.join(DATA_DIR, "experiments")
os.makedirs(EXPERIMENTS_DIR, exist_ok=True)

# Config
SCENARIOS = ["stable", "single-link", "all-links", "sensor-death"]
METHODS = ["mrhof", "predictive"]
NUM_SEEDS = 30
BASE_SEED = 42
SEEDS = list(range(BASE_SEED, BASE_SEED + NUM_SEEDS))
T_CRIT_95 = 2.045  # two-sided, df=29


def run_one(scenario: str, method: str, seed: int) -> dict:
    """Run one combo, read the generated CSVs, return a metrics dict."""
    config.SEED = seed
    scenarios.SCENARIO = scenario
    importlib.reload(sim)

    with contextlib.redirect_stdout(io.StringIO()):
        sim.run(publish_to_mqtt=False, method=method)

    tag = f"{scenario}_{method}_seed{seed}"
    msg_path = os.path.join(DATA_DIR, f"{tag}_messages.csv")
    switch_path = os.path.join(DATA_DIR, f"{tag}_switches.csv")
    dec_path = os.path.join(DATA_DIR, f"{tag}_predictive_decisions.csv")

    routine_gen = routine_del = 0
    alarm_gen = alarm_on = alarm_late = alarm_lost = 0

    with open(msg_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["msg_type"] == "routine":
                routine_gen += 1
                if row["status"] == "delivered":
                    routine_del += 1
            else:
                alarm_gen += 1
                if row["status"] == "on_time":
                    alarm_on += 1
                elif row["status"] == "late":
                    alarm_late += 1
                else:
                    alarm_lost += 1

    with open(switch_path, newline="", encoding="utf-8") as f:
        switches = sum(1 for _ in csv.DictReader(f))

    # Clean up per-run files so we don't drown in output
    for p in (msg_path, switch_path, dec_path):
        if os.path.exists(p):
            os.remove(p)

    return {
        "scenario": scenario,
        "method": method,
        "seed": seed,
        "alarm_generated": alarm_gen,
        "alarm_on_time": alarm_on,
        "alarm_late": alarm_late,
        "alarm_lost": alarm_lost,
        "alarm_miss_pct": (alarm_late + alarm_lost) / alarm_gen * 100 if alarm_gen else 0,
        "routine_generated": routine_gen,
        "routine_delivered": routine_del,
        "routine_delivery_pct": routine_del / routine_gen * 100 if routine_gen else 0,
        "parent_switches": switches,
    }


def summarize(results):
    groups = defaultdict(list)
    for r in results:
        groups[(r["scenario"], r["method"])].append(r)

    summary = []
    for (scenario, method), rows in groups.items():
        misses = [r["alarm_miss_pct"] for r in rows]
        routines = [r["routine_delivery_pct"] for r in rows]
        switches = [r["parent_switches"] for r in rows]
        n = len(misses)
        m_mean = mean(misses)
        m_sd = stdev(misses) if n > 1 else 0
        m_ci = T_CRIT_95 * m_sd / (n ** 0.5) if n > 1 else 0
        summary.append({
            "scenario": scenario, "method": method, "n": n,
            "alarm_miss_mean": round(m_mean, 2),
            "alarm_miss_sd": round(m_sd, 2),
            "alarm_miss_ci95": round(m_ci, 2),
            "routine_delivery_mean": round(mean(routines), 2),
            "routine_delivery_sd": round(stdev(routines) if n > 1 else 0, 2),
            "parent_switches_mean": round(mean(switches), 1),
            "parent_switches_sd": round(stdev(switches) if n > 1 else 0, 1),
        })
    return summary


def paired_test(results):
    by_key = defaultdict(dict)
    for r in results:
        by_key[(r["scenario"], r["seed"])][r["method"]] = r["alarm_miss_pct"]

    out = []
    for scenario in SCENARIOS:
        diffs = []
        for seed in SEEDS:
            pair = by_key.get((scenario, seed), {})
            if "mrhof" in pair and "predictive" in pair:
                diffs.append(pair["predictive"] - pair["mrhof"])
        if not diffs:
            continue
        n = len(diffs)
        d_mean = mean(diffs)
        d_sd = stdev(diffs) if n > 1 else 0
        se = d_sd / (n ** 0.5) if n > 0 else 0
        t_stat = d_mean / se if se > 0 else 0
        out.append({
            "scenario": scenario,
            "n_pairs": n,
            "mean_diff_pct": round(d_mean, 2),
            "ci95_half": round(T_CRIT_95 * se, 2),
            "t_stat": round(t_stat, 2),
            "significant_p05": "YES" if abs(t_stat) > T_CRIT_95 else "no",
            "pred_wins": sum(1 for d in diffs if d < -0.01),
            "ties": sum(1 for d in diffs if abs(d) <= 0.01),
            "mrhof_wins": sum(1 for d in diffs if d > 0.01),
        })
    return out


def plot_bars(summary, out_path):
    fig, ax = plt.subplots(figsize=(11, 6))
    mrhof_m, mrhof_ci, pred_m, pred_ci = [], [], [], []
    for s in SCENARIOS:
        for row in summary:
            if row["scenario"] == s and row["method"] == "mrhof":
                mrhof_m.append(row["alarm_miss_mean"])
                mrhof_ci.append(row["alarm_miss_ci95"])
            if row["scenario"] == s and row["method"] == "predictive":
                pred_m.append(row["alarm_miss_mean"])
                pred_ci.append(row["alarm_miss_ci95"])

    x = np.arange(len(SCENARIOS))
    width = 0.35
    b1 = ax.bar(x - width/2, mrhof_m, width, yerr=mrhof_ci,
                label="MRHOF (baseline)", color="#888888", capsize=5)
    b2 = ax.bar(x + width/2, pred_m, width, yerr=pred_ci,
                label="Predictive (ours)", color="#2b7cf4", capsize=5)

    ax.set_ylabel("Alarm deadline-miss ratio (%)")
    ax.set_title(f"Alarm Miss Ratio by Scenario\n"
                 f"{NUM_SEEDS} seeds per bar, 95% confidence intervals")
    ax.set_xticks(x)
    ax.set_xticklabels(SCENARIOS)
    ax.legend(loc="upper left")
    ax.grid(True, axis="y", alpha=0.3)

    for bar, v in zip(b1, mrhof_m):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
                f"{v:.1f}%", ha="center", fontsize=9)
    for bar, v in zip(b2, pred_m):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
                f"{v:.1f}%", ha="center", fontsize=9)

    plt.tight_layout()
    plt.savefig(out_path, dpi=150)
    print(f"Saved chart: {out_path}")


def main():
    total = len(SCENARIOS) * len(METHODS) * len(SEEDS)
    print(f"Running {total} experiments "
          f"({len(SEEDS)} seeds x {len(SCENARIOS)} scenarios x {len(METHODS)} methods)")
    print(f"Estimated 10-20 minutes.\n")

    results = []
    start = time.time()
    done = 0

    for scenario in SCENARIOS:
        for method in METHODS:
            for seed in SEEDS:
                r = run_one(scenario, method, seed)
                results.append(r)
                done += 1
                elapsed = time.time() - start
                eta = elapsed / done * (total - done)
                print(f"  [{done:3d}/{total}] {scenario:13s} {method:10s} "
                      f"seed={seed}  miss={r['alarm_miss_pct']:5.1f}%  "
                      f"(elapsed {elapsed:.0f}s, ETA {eta:.0f}s)")

    # Save raw
    raw_csv = os.path.join(EXPERIMENTS_DIR, "raw_results.csv")
    with open(raw_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader()
        w.writerows(results)

    # Summarize
    summary = summarize(results)
    summary_csv = os.path.join(EXPERIMENTS_DIR, "summary.csv")
    with open(summary_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)

    print("\n" + "=" * 92)
    print(f"SUMMARY  —  across {NUM_SEEDS} seeds (same seed range used for both methods)")
    print("Alarm miss: mean +/- 95% CI (t-dist, df=29). Others: mean +/- SD.")
    print("Topology rule: every seed produces a gateway-connected network")
    print("(repair applied if initial random placement was disconnected).")
    print("=" * 92)
    print(f"{'Scenario':<15} {'Method':<12} {'Alarm miss %':>20} "
          f"{'Routine deliv %':>20} {'Switches':>16}")
    print("-" * 92)
    for s in sorted(summary, key=lambda x: (SCENARIOS.index(x["scenario"]), x["method"])):
        print(f"{s['scenario']:<15} {s['method']:<12} "
              f"{s['alarm_miss_mean']:>10.1f} +/- {s['alarm_miss_ci95']:>5.1f}   "
              f"{s['routine_delivery_mean']:>10.1f} +/- {s['routine_delivery_sd']:>5.1f}   "
              f"{s['parent_switches_mean']:>8.1f} +/- {s['parent_switches_sd']:>4.1f}")

    # Paired comparison
    comparisons = paired_test(results)
    comp_csv = os.path.join(EXPERIMENTS_DIR, "paired_comparisons.csv")
    with open(comp_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(comparisons[0].keys()))
        w.writeheader()
        w.writerows(comparisons)

    print("\n" + "=" * 92)
    print("PAIRED COMPARISON  —  predictive vs mrhof (same seed each row)")
    print("negative mean_diff = predictive has fewer misses = predictive wins")
    print("=" * 92)
    print(f"{'Scenario':<15} {'Mean diff pp':>14} {'95% CI pp':>12} "
          f"{'t-stat':>8} {'Significant?':>14} {'Pred wins':>10} {'Ties':>6} {'MRHOF wins':>12}")
    print("-" * 92)
    for c in sorted(comparisons, key=lambda x: SCENARIOS.index(x["scenario"])):
        print(f"{c['scenario']:<15} {c['mean_diff_pct']:>+12.2f}%  "
              f"+/-{c['ci95_half']:>5.2f}%   "
              f"{c['t_stat']:>+7.2f}   {c['significant_p05']:>14}  "
              f"{c['pred_wins']:>9}  {c['ties']:>5}  {c['mrhof_wins']:>11}")
    print("=" * 92)

    # Plot
    plot_path = os.path.join(EXPERIMENTS_DIR, "alarm_miss_comparison.png")
    plot_bars(summary, plot_path)

    print(f"\nTotal time: {(time.time()-start)/60:.1f} minutes")
    print(f"\nRaw data:       {raw_csv}")
    print(f"Summary:        {summary_csv}")
    print(f"Paired tests:   {comp_csv}")
    print(f"Chart:          {plot_path}")


if __name__ == "__main__":
    main()