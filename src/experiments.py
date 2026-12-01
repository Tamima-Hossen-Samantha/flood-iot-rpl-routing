"""Multi-seed experiment runner.

Runs every (scenario x method x seed) combination by calling sim.run()
directly (no module reloading), then writes:

  data/experiments/<label>/raw_results.csv        one row per run
  data/experiments/<label>/summary.csv            per (scenario, method) mean, 95% CI
  data/experiments/<label>/paired_comparisons.csv per scenario, each method vs mrhof
  data/experiments/<label>/alarm_outcomes.csv     one row per alarm per method
                                                  (input for per-alarm paired tests)
  data/experiments/<label>/alarm_miss_comparison.png

Usage:
  python src/experiments.py                         # dev seeds 42..71
  python src/experiments.py --start 72 --count 30 --label confirm_72_101
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from collections import defaultdict

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import config
import scenarios as scn
import sim
from logging_utils import DATA_DIR
from stats_utils import mean_ci, paired_t

BASELINE = "mrhof"


def run_one(scenario_name: str, method: str, seed: int, target: int,
            routine_interval_s: float):
    r = sim.run(seed=seed, scenario=scn.preset(scenario_name, target=target), method=method,
                routine_interval_s=routine_interval_s)
    s = r.stats
    row = {
        "scenario": scenario_name,
        "method": method,
        "seed": seed,
        "routine_interval_s": routine_interval_s,
        "topology_hash": r.topology_hash,
        "alarm_generated": s["alarms_generated"],
        "alarm_on_time": s["alarms_on_time"],
        "alarm_late": s["alarms_late"],
        "alarm_lost": s["alarms_lost"],
        "alarm_suppressed": s["alarms_suppressed"],
        "alarm_miss_pct": round(100 * r.alarm_miss_rate, 4),
        "offered_alarm_miss_pct": round(100 * r.offered_alarm_miss_rate, 4),
        "routine_generated": s["routine_generated"],
        "routine_delivered": s["routine_delivered"],
        "routine_delivery_pct": round(100 * r.routine_delivery_rate, 4),
        "routine_suppressed": s["routine_suppressed"],
        "parent_switches": r.total_switches,
        "dio_sent": r.dio_sent,
        "probes_sent": r.probes["regular_sent"] + r.probes["recovery_sent"],
        "energy_used": round(r.energy_used, 1),
        "operational_sensors": r.operational_sensors,
        "broken_chains": len(r.broken_chains),
    }
    return row, r.alarm_outcomes()


def summarize(rows, scenarios_, methods):
    out = []
    for scenario in scenarios_:
        for method in methods:
            g = [r for r in rows if r["scenario"] == scenario and r["method"] == method]
            if not g:
                continue
            m, sd, ci = mean_ci([r["alarm_miss_pct"] for r in g])
            rm, rsd, _ = mean_ci([r["routine_delivery_pct"] for r in g])
            sm, ssd, _ = mean_ci([r["parent_switches"] for r in g])
            om, _, oci = mean_ci([r["offered_alarm_miss_pct"] for r in g])
            em, _, _ = mean_ci([r["energy_used"] for r in g])
            opm, _, _ = mean_ci([r["operational_sensors"] for r in g])
            out.append({
                "scenario": scenario, "method": method, "n": len(g),
                "alarm_miss_mean": round(m, 2), "alarm_miss_sd": round(sd, 2),
                "alarm_miss_ci95": round(ci, 2),
                "routine_delivery_mean": round(rm, 2), "routine_delivery_sd": round(rsd, 2),
                "parent_switches_mean": round(sm, 1), "parent_switches_sd": round(ssd, 1),
                "offered_miss_mean": round(om, 2), "offered_miss_ci95": round(oci, 2),
                "energy_used_mean": round(em, 1), "operational_sensors_mean": round(opm, 2),
                "alarms_suppressed_total": sum(r["alarm_suppressed"] for r in g),
            })
    return out


def paired(rows, scenarios_, methods, seeds):
    by = {(r["scenario"], r["method"], r["seed"]): r for r in rows}
    out = []
    for scenario in scenarios_:
        for method in methods:
            if method == BASELINE:
                continue
            diffs = []
            for seed in seeds:
                a = by.get((scenario, BASELINE, seed))
                b = by.get((scenario, method, seed))
                if a and b:
                    diffs.append(b["alarm_miss_pct"] - a["alarm_miss_pct"])
            if not diffs:
                continue
            t = paired_t(diffs)
            out.append({
                "scenario": scenario, "method": method, "vs": BASELINE,
                "n_pairs": t["n"],
                "mean_diff_pct": round(t["mean"], 2),
                "ci95_half": round(t["ci_half"], 2),
                "t_stat": round(t["t"], 2),
                "significant_p05": "YES" if t["significant"] else "no",
                "method_wins": sum(1 for d in diffs if d < -0.01),
                "ties": sum(1 for d in diffs if abs(d) <= 0.01),
                "baseline_wins": sum(1 for d in diffs if d > 0.01),
            })
    return out


def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def plot_bars(summary, scenarios_, methods, out_path, n_seeds):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    fig, ax = plt.subplots(figsize=(11, 6))
    x = np.arange(len(scenarios_))
    width = 0.8 / len(methods)
    for i, method in enumerate(methods):
        means, cis = [], []
        for s in scenarios_:
            row = next((r for r in summary if r["scenario"] == s and r["method"] == method), None)
            means.append(row["alarm_miss_mean"] if row else 0)
            cis.append(row["alarm_miss_ci95"] if row else 0)
        bars = ax.bar(x - 0.4 + width * (i + 0.5), means, width, yerr=cis,
                      label=method, capsize=4)
        for bar, v in zip(bars, means):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.5,
                    f"{v:.1f}", ha="center", fontsize=8)
    ax.set_ylabel("Alarm deadline-miss ratio (%)")
    ax.set_title(f"Alarm miss ratio by scenario ({n_seeds} seeds, 95% CI)")
    ax.set_xticks(x)
    ax.set_xticklabels(scenarios_)
    ax.legend(loc="upper left")
    ax.grid(True, axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(out_path, dpi=150)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=42, help="first seed")
    ap.add_argument("--count", type=int, default=30, help="number of seeds")
    ap.add_argument("--label", default=None, help="output folder name")
    ap.add_argument("--scenarios", nargs="+", default=list(scn.PRESETS))
    ap.add_argument("--methods", nargs="+", default=list(sim.METHODS))
    ap.add_argument("--target", type=int, default=17)
    ap.add_argument("--routine", type=float, default=config.ROUTINE_INTERVAL_S,
                    help="seconds between routine readings (60 primary, 5 high load)")
    args = ap.parse_args()

    seeds = list(range(args.start, args.start + args.count))
    from guard import require_clean_for
    require_clean_for(seeds)
    label = args.label or f"seeds_{seeds[0]}_{seeds[-1]}_routine{args.routine:g}"
    out_dir = os.path.join(DATA_DIR, "experiments", label)
    os.makedirs(out_dir, exist_ok=True)

    total = len(args.scenarios) * len(args.methods) * len(seeds)
    print(f"Running {total} runs -> {out_dir}")
    rows, alarm_rows = [], []
    t0 = time.time()
    done = 0
    for scenario in args.scenarios:
        for seed in seeds:
            for method in args.methods:
                row, outcomes = run_one(scenario, method, seed, args.target, args.routine)
                rows.append(row)
                for (sensor, gen), status in outcomes.items():
                    alarm_rows.append({"scenario": scenario, "seed": seed, "method": method,
                                       "sensor_id": sensor, "generated_at_s": gen,
                                       "status": status})
                done += 1
                if done % 20 == 0 or done == total:
                    el = time.time() - t0
                    print(f"  [{done:4d}/{total}] elapsed {el:5.0f}s, "
                          f"ETA {el / done * (total - done):5.0f}s")

    summary = summarize(rows, args.scenarios, args.methods)
    comps = paired(rows, args.scenarios, args.methods, seeds)
    write_csv(os.path.join(out_dir, "raw_results.csv"), rows)
    write_csv(os.path.join(out_dir, "summary.csv"), summary)
    write_csv(os.path.join(out_dir, "paired_comparisons.csv"), comps)
    write_csv(os.path.join(out_dir, "alarm_outcomes.csv"), alarm_rows)
    plot_bars(summary, args.scenarios, args.methods,
              os.path.join(out_dir, "alarm_miss_comparison.png"), len(seeds))

    print(f"\nSUMMARY  routine interval {args.routine:g} s  (alarm miss %: mean +/- 95% CI)")
    print(f"{'Scenario':<14}{'Method':<13}{'Alarm miss %':>17}{'Offered %':>10}{'Routine %':>10}"
          f"{'Switches':>9}{'Energy':>8}{'Alive':>6}{'Suppr':>6}")
    for s in summary:
        print(f"{s['scenario']:<14}{s['method']:<13}"
              f"{s['alarm_miss_mean']:>8.2f} +/- {s['alarm_miss_ci95']:<4.2f}"
              f"{s['offered_miss_mean']:>10.2f}{s['routine_delivery_mean']:>10.2f}"
              f"{s['parent_switches_mean']:>9.1f}{s['energy_used_mean']:>8.0f}"
              f"{s['operational_sensors_mean']:>6.1f}{s['alarms_suppressed_total']:>6}")
    print(f"\nPAIRED vs {BASELINE} (negative = fewer misses than {BASELINE})")
    print(f"{'Scenario':<14}{'Method':<14}{'diff pp':>9}{'95% CI':>10}{'t':>7}{'sig':>5}"
          f"{'W/T/L':>12}")
    for c in comps:
        print(f"{c['scenario']:<14}{c['method']:<14}{c['mean_diff_pct']:>+9.2f}"
              f"{c['ci95_half']:>10.2f}{c['t_stat']:>7.2f}{c['significant_p05']:>5}"
              f"{c['method_wins']:>5}/{c['ties']}/{c['baseline_wins']}")
    print(f"\nDone in {(time.time() - t0) / 60:.1f} min. Files in {out_dir}")


if __name__ == "__main__":
    main()
