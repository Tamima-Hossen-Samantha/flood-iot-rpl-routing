"""Fixed-cohort, event-window alarm miss metric.

Definitions (frozen in docs/evaluation_plan.md):
  cohort   target sensor + its INITIAL-DODAG descendants. Computed from the
           initial DODAG, which is identical for every method on a seed, so the
           cohort is fixed before methods diverge.
  window   flood window [start_s - 40, end_s) = [20, 180) s for the presets.
  alarms   every scheduled alarm from a cohort sensor generated in the window,
           matched across methods by identity (sensor, generation time).
  miss     status is not "on_time": late, lost, or suppressed (sensor dead).
  rate     misses / eligible alarms, per seed. Seeds with zero eligible alarms
           have an undefined rate and are excluded (reported as "skip").

Analyses:
  PRIMARY    per-seed paired difference (method - mrhof) in miss rate; mean,
             95% t CI, two-sided t test. Each deployment weighs equally.
  SECONDARY  pooled difference (all eligible alarms together) with a 95%
             paired seed-cluster bootstrap CI (resample seeds, 5000 draws,
             fixed RNG seed 20261128).
  SUPPLEMENT exact McNemar on discordant alarm pairs (ignores clustering;
             descriptive only).

Usage:
  python src/event_metric.py --start 42 --count 30            # development seeds
  python src/event_metric.py --start 72 --count 30 --label confirm_72_101
"""

from __future__ import annotations

import argparse
import csv
import os
import random
import sys
from collections import defaultdict

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import scenarios as scn
import sim
from config import ROUTINE_INTERVAL_S
from logging_utils import DATA_DIR
from traffic import FLOOD_LEAD_TIME_S
from stats_utils import paired_t, mcnemar_exact

BOOTSTRAP_DRAWS = 5000
BOOTSTRAP_SEED = 20261128


def initial_subtree(initial_parent: dict, target: int) -> set[int]:
    children = defaultdict(list)
    for nid, p in initial_parent.items():
        if p is not None:
            children[p].append(nid)
    sub, stack = {target}, [target]
    while stack:
        cur = stack.pop()
        for c in children.get(cur, []):
            if c not in sub:
                sub.add(c)
                stack.append(c)
    return sub


def window_alarms(result, cohort, start, end) -> dict:
    """{(sensor, gen): missed?} for cohort alarms generated in [start, end)."""
    out = {}
    for (sensor, gen), status in result.alarm_outcomes().items():
        if sensor in cohort and start <= float(gen) < end:
            out[(sensor, gen)] = status != "on_time"
    return out


def cluster_bootstrap(per_seed: list[tuple[int, int, int]], draws=BOOTSTRAP_DRAWS,
                      seed=BOOTSTRAP_SEED) -> tuple[float, float, float]:
    """per_seed = [(n_eligible, base_miss, method_miss)]. Returns
    (pooled diff, ci_low, ci_high) in rate units, resampling whole seeds."""
    n = sum(x[0] for x in per_seed)
    point = (sum(x[2] for x in per_seed) - sum(x[1] for x in per_seed)) / n
    rng = random.Random(seed)
    k = len(per_seed)
    vals = []
    for _ in range(draws):
        sample = [per_seed[rng.randrange(k)] for _ in range(k)]
        ns = sum(x[0] for x in sample)
        vals.append((sum(x[2] for x in sample) - sum(x[1] for x in sample)) / ns)
    vals.sort()
    return point, vals[int(0.025 * draws)], vals[int(0.975 * draws) - 1]


def analyze(scenario_name: str, seeds: list[int], method: str = "predictive",
            target: int = 17, routine_interval_s: float = ROUTINE_INTERVAL_S,
            quiet: bool = False, csv_path: str | None = None,
            baseline: str = "mrhof", cohort_mode: str = "subtree",
            cache: dict | None = None) -> dict:
    """Paired comparison of `method` against `baseline` on the event metric.
    cohort_mode: "subtree" (target + initial descendants; PRIMARY) or
                 "target" (target sensor only; SECONDARY).
    cache: optional dict reused across calls to avoid re-running identical sims."""
    cfg = scn.preset(scenario_name, target=target)
    start, end = scn.flood_window(cfg, FLOOD_LEAD_TIME_S) or (cfg.start_s, cfg.end_s)

    diffs, rows, clusters = [], [], []
    only_base_ok = only_method_ok = 0
    def get(m, seed):
        key = (scenario_name, m, seed, routine_interval_s, target)
        if cache is not None and key in cache:
            return cache[key]
        r = sim.run(seed=seed, scenario=cfg, method=m, routine_interval_s=routine_interval_s)
        if cache is not None:
            cache[key] = r
        return r

    for seed in seeds:
        base = get(baseline, seed)
        meth = get(method, seed)
        cohort = (initial_subtree(base.initial_parent, target)
                  if cohort_mode == "subtree" else {target})
        a = window_alarms(base, cohort, start, end)
        b = window_alarms(meth, cohort, start, end)
        assert a.keys() == b.keys(), "alarm schedules differ between methods"
        if not a:
            rows.append((seed, base.topology_hash, len(cohort), 0, 0, 0, None))
            continue
        for k in a:
            if a[k] and not b[k]:
                only_method_ok += 1
            elif b[k] and not a[k]:
                only_base_ok += 1
        m_miss, p_miss = sum(a.values()), sum(b.values())
        d = (p_miss - m_miss) / len(a)
        diffs.append(d)
        clusters.append((len(a), m_miss, p_miss))
        rows.append((seed, base.topology_hash, len(cohort), len(a), m_miss, p_miss, d))

    t = paired_t(diffs) if len(diffs) > 1 else None
    boot = cluster_bootstrap(clusters) if clusters else None
    p_mc = mcnemar_exact(only_base_ok, only_method_ok)

    if csv_path:
        os.makedirs(os.path.dirname(csv_path), exist_ok=True)
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["seed", "topology_hash", "cohort_size", "eligible_alarms",
                        f"{baseline}_miss", f"{method}_miss", "diff_rate"])
            for r in rows:
                w.writerow(list(r[:6]) + ["" if r[6] is None else f"{r[6]:.6f}"])

    if not quiet:
        print(f"\n{'=' * 82}\nEVENT METRIC [{cohort_mode}] — {scenario_name}, {method} vs {baseline}, routine "
              f"{routine_interval_s:g} s, window [{start:g}, {end:g}) s, seeds {seeds[0]}..{seeds[-1]}"
              f"\n{'=' * 82}")
        print(f"  {'seed':>4} {'cohort':>6} {'alarms':>6} {'m_miss':>6} {'x_miss':>6} {'diff pp':>8}")
        for seed, _h, c, n, mm, pm, d in rows:
            ds = f"{100 * d:+8.2f}" if d is not None else "    skip"
            print(f"  {seed:>4} {c:>6} {n:>6} {mm:>6} {pm:>6} {ds}")
        if t:
            print(f"\n  PRIMARY   per-seed paired ({t['n']} seeds): mean {100 * t['mean']:+.2f} pp, "
                  f"95% CI [{100 * (t['mean'] - t['ci_half']):+.2f}, {100 * (t['mean'] + t['ci_half']):+.2f}], "
                  f"t={t['t']:.2f} (crit {t['t_crit']:.3f}), significant: "
                  f"{'YES' if t['significant'] else 'no'}")
        if boot:
            print(f"  SECONDARY pooled: {100 * boot[0]:+.2f} pp, cluster-bootstrap 95% CI "
                  f"[{100 * boot[1]:+.2f}, {100 * boot[2]:+.2f}]")
        print(f"  SUPPLEMENT McNemar: only-{baseline}-delivered={only_base_ok}, "
              f"only-{method}-delivered={only_method_ok}, exact p={p_mc:.4f}")
    return {"t": t, "bootstrap": boot, "method": method, "baseline": baseline,
            "base_rate_mean": (sum(r[4] / r[3] for r in rows if r[6] is not None)
                               / max(1, sum(1 for r in rows if r[6] is not None))),
            "method_rate_mean": (sum(r[5] / r[3] for r in rows if r[6] is not None)
                                 / max(1, sum(1 for r in rows if r[6] is not None))), "mcnemar_p": p_mc, "only_base_ok": only_base_ok,
            "only_method_ok": only_method_ok, "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=42)
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--methods", nargs="+", default=["predictive"])
    ap.add_argument("--baseline", default="mrhof")
    ap.add_argument("--cohort", choices=["subtree", "target"], default="subtree")
    ap.add_argument("--scenarios", nargs="+", default=["single-link", "all-links"])
    ap.add_argument("--routine", type=float, default=ROUTINE_INTERVAL_S)
    ap.add_argument("--label", default=None, help="write per-seed CSVs under data/experiments/<label>/")
    args = ap.parse_args()
    seeds = list(range(args.start, args.start + args.count))
    from guard import require_clean_for
    require_clean_for(seeds)
    for s in args.scenarios:
        for m in args.methods:
            path = (os.path.join(DATA_DIR, "experiments", args.label,
                                 f"event_{args.cohort}_{s}_{m}_vs_{args.baseline}_routine{args.routine:g}.csv")
                    if args.label else None)
            analyze(s, seeds, method=m, routine_interval_s=args.routine, csv_path=path,
                    baseline=args.baseline, cohort_mode=args.cohort)


if __name__ == "__main__":
    main()
