"""
diagnose_forecast.py - Does slope extrapolation beat persistence?

Mirrors the deployed PredictiveRouter's forecast algorithm:
  - EWMA alpha=0.3 on noisy probes every 15s
  - Least-squares linear fit over samples within the last SLOPE_WINDOW_S seconds
  - 30s horizon, predicted = measured + slope_per_s * horizon
  - Cap predicted at 2x measured, floor at 1.0
  - Fall back to persistence when fewer than MIN_SLOPE_SAMPLES samples

For each forecast origin t, compares:
  - slope prediction of measured ETX at t+30
  - persistence prediction (= measured at t)
against the actual measured value at t+30. Reports MAE and paired per-seed CI.
"""

import csv
import math
import os
import random

# Match the deployed predictor
ALPHA = 0.3
PROBE_INTERVAL = 15
EVAL_INTERVAL = 10
HORIZON = 30
SLOPE_WINDOW_S = 45.0
MIN_SLOPE_SAMPLES = 3
CAP_MULTIPLIER = 2.0

# Scenario: single-link degradation
SIM_DURATION = 300
DEGRADE_START = 60
DEGRADE_END = 180
DEGRADE_MULT = 4.0
BASE_TRUE_ETX = 1.5


def true_etx(t):
    if t < DEGRADE_START:
        return BASE_TRUE_ETX
    if t < DEGRADE_END:
        frac = (t - DEGRADE_START) / (DEGRADE_END - DEGRADE_START)
        return BASE_TRUE_ETX * (1.0 + frac * (DEGRADE_MULT - 1.0))
    return BASE_TRUE_ETX * DEGRADE_MULT


def fit_slope_per_second(samples):
    """Least-squares slope (per second) over list of (t, y) tuples."""
    n = len(samples)
    xs = [p[0] for p in samples]
    ys = [p[1] for p in samples]
    xm = sum(xs) / n
    ym = sum(ys) / n
    num = sum((x - xm) * (y - ym) for x, y in zip(xs, ys))
    den = sum((x - xm) ** 2 for x in xs)
    if den <= 0:
        return 0.0
    return num / den


def run_one(seed):
    rng = random.Random(seed)
    measured = BASE_TRUE_ETX
    history = []
    rows = []

    for t in range(SIM_DURATION + 1):
        if t % PROBE_INTERVAL == 0:
            noise = rng.uniform(0.7, 1.3)
            sample = true_etx(t) * noise
            measured = ALPHA * sample + (1 - ALPHA) * measured
            history.append((t, measured))
            cutoff = t - SLOPE_WINDOW_S
            history = [p for p in history if p[0] >= cutoff]

        if t % EVAL_INTERVAL == 0 and len(history) >= MIN_SLOPE_SAMPLES:
            slope_per_s = fit_slope_per_second(history)
            predicted = measured + slope_per_s * HORIZON
            predicted = max(1.0, predicted)
            predicted = min(predicted, CAP_MULTIPLIER * measured)
            rows.append({
                't': t,
                'measured': round(measured, 4),
                'slope_per_s': round(slope_per_s, 6),
                'predicted': round(predicted, 4),
                'persistence': round(measured, 4),
                'true_now': round(true_etx(t), 4),
                'true_future': round(true_etx(t + HORIZON), 4),
            })

    by_t = {r['t']: r['measured'] for r in rows}
    for r in rows:
        r['actual_future_measured'] = by_t.get(r['t'] + HORIZON)

    return rows


def main():
    detail_rows = run_one(seed=42)

    os.makedirs('data/diagnostics', exist_ok=True)
    out = 'data/diagnostics/forecast_trace_seed42.csv'
    with open(out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=detail_rows[0].keys())
        w.writeheader()
        w.writerows(detail_rows)

    all_slope = []
    all_pers = []
    per_seed = []

    for seed in range(42, 72):
        rs = run_one(seed=seed)
        s = [abs(r['predicted'] - r['actual_future_measured'])
             for r in rs if r['actual_future_measured'] is not None]
        p = [abs(r['persistence'] - r['actual_future_measured'])
             for r in rs if r['actual_future_measured'] is not None]
        if s and p:
            per_seed.append((seed, sum(s) / len(s), sum(p) / len(p)))
            all_slope.extend(s)
            all_pers.extend(p)

    mae_slope = sum(all_slope) / len(all_slope)
    mae_pers = sum(all_pers) / len(all_pers)

    deg_per_seed = []
    for seed in range(42, 72):
        rs = run_one(seed=seed)
        s = []
        p = []
        for r in rs:
            if (DEGRADE_START <= r['t'] <= DEGRADE_END
                    and r['actual_future_measured'] is not None):
                s.append(abs(r['predicted'] - r['actual_future_measured']))
                p.append(abs(r['persistence'] - r['actual_future_measured']))
        if s and p:
            deg_per_seed.append((seed, sum(s) / len(s), sum(p) / len(p)))

    mae_slope_deg = (sum(x[1] * 1 for x in deg_per_seed) / len(deg_per_seed)
                     if deg_per_seed else 0)
    mae_pers_deg = (sum(x[2] * 1 for x in deg_per_seed) / len(deg_per_seed)
                    if deg_per_seed else 0)

    print(f"Forecast skill test - 30 seeds (42..71), single-link scenario")
    print(f"  Horizon: {HORIZON}s, slope window: {SLOPE_WINDOW_S}s,"
          f" probe: {PROBE_INTERVAL}s, EWMA alpha: {ALPHA}")
    print(f"  Algorithm: least-squares linear regression on timestamped samples")
    print()
    print(f"OVERALL (full simulation):")
    print(f"  MAE slope forecast:  {mae_slope:.4f}")
    print(f"  MAE persistence:     {mae_pers:.4f}")
    if mae_slope < mae_pers:
        pct = (mae_pers - mae_slope) / mae_pers * 100
        print(f"  --> Slope is {pct:.1f}% better than persistence.")
    else:
        pct = (mae_slope - mae_pers) / mae_pers * 100
        print(f"  --> Slope is {pct:.1f}% WORSE than persistence.")
    print()
    print(f"DURING DEGRADATION WINDOW (forecast origins t={DEGRADE_START}..{DEGRADE_END}):")
    print(f"  MAE slope forecast:  {mae_slope_deg:.4f}")
    print(f"  MAE persistence:     {mae_pers_deg:.4f}")
    if mae_slope_deg < mae_pers_deg:
        pct = (mae_pers_deg - mae_slope_deg) / mae_pers_deg * 100
        print(f"  --> Slope is {pct:.1f}% better than persistence in-window.")
    else:
        pct = (mae_slope_deg - mae_pers_deg) / mae_pers_deg * 100
        print(f"  --> Slope is {pct:.1f}% WORSE than persistence in-window.")
    print()

    # Paired per-seed CI on MAE difference (overall)
    diffs = [s - p for _, s, p in per_seed]
    n = len(diffs)
    md = sum(diffs) / n
    var = sum((d - md) ** 2 for d in diffs) / (n - 1)
    sd = math.sqrt(var)
    ci = 2.045 * sd / math.sqrt(n)
    print(f"PAIRED MAE difference (slope - persistence) across {n} seeds:")
    print(f"  Overall:    mean {md:+.4f}   95% CI +/- {ci:.4f}"
          f"   improvement sig?: {md + ci < 0}")

    diffs_d = [s - p for _, s, p in deg_per_seed]
    n_d = len(diffs_d)
    md_d = sum(diffs_d) / n_d
    var_d = sum((d - md_d) ** 2 for d in diffs_d) / (n_d - 1)
    sd_d = math.sqrt(var_d)
    ci_d = 2.045 * sd_d / math.sqrt(n_d)
    print(f"  In-window:  mean {md_d:+.4f}   95% CI +/- {ci_d:.4f}"
          f"   improvement sig?: {md_d + ci_d < 0}")
    print()
    print(f"Per-seed MAE (first 10 seeds):")
    print(f"  {'seed':>5} {'slope_mae':>10} {'pers_mae':>10} {'ratio':>8}")
    for seed, s, p in per_seed[:10]:
        ratio = s / p if p > 0 else 0
        print(f"  {seed:>5} {s:>10.4f} {p:>10.4f} {ratio:>8.3f}")
    print()
    print(f"Detailed trace of seed 42 saved: {out}")


if __name__ == '__main__':
    main()