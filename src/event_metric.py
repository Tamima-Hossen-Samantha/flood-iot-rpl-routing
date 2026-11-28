"""Fixed-cohort, event-window alarm miss metric.

For each seed/scenario, runs sim.run() for both methods, then reads the
per-run messages CSVs written by sim.run() and computes:
  - cohort: sensor DEGRADE_TARGET + its initial-DODAG descendants
            (method-neutral: both methods share the same eligible set)
  - window: water-rise onset to link-degradation end
  - miss:   late OR lost
  - test:   paired per-seed t-test, df=n-1

Takes about 1 minute total.
"""

import contextlib
import csv
import io
import math
import os
import sys
from collections import defaultdict

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SRC_DIR)

SEEDS = list(range(42, 72))
SCENARIOS = ["single-link", "all-links"]


def reload_sim_chain():
    """Clear sim-dependent modules so they re-pick up config.SEED next import."""
    for mod in ['sim', 'traffic', 'routing', 'routing_predictive',
                'probing', 'battery', 'network', 'dodag',
                'logging_utils', 'scenarios', 'config']:
        sys.modules.pop(mod, None)


def initial_subtree(seed):
    """Sensor DEGRADE_TARGET + its initial-DODAG descendants. Method-neutral."""
    from network import make_network
    from dodag import build_dodag
    import scenarios as s
    nodes = make_network(n_random=25, n_far=5, seed=seed)
    initial = build_dodag(nodes)
    children = defaultdict(list)
    for nid, info in initial.items():
        p = info["parent"]
        if p is not None:
            children[p].append(nid)
    subtree = {s.DEGRADE_TARGET}
    stack = [s.DEGRADE_TARGET]
    while stack:
        cur = stack.pop()
        for c in children.get(cur, []):
            if c not in subtree:
                subtree.add(c)
                stack.append(c)
    return subtree


def event_alarms(msg_path, cohort, event_start, event_end):
    eligible = 0
    miss = 0
    with open(msg_path, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            if row['msg_type'] != 'alarm':
                continue
            if int(row['sensor_id']) not in cohort:
                continue
            t_gen = float(row['generated_at_s'])
            if not (event_start <= t_gen < event_end):
                continue
            eligible += 1
            if row['status'] in ('late', 'lost'):
                miss += 1
    return eligible, miss


def paired_test(diffs):
    n = len(diffs)
    if n < 2:
        return None
    mean = sum(diffs) / n
    var = sum((d - mean) ** 2 for d in diffs) / (n - 1)
    sd = math.sqrt(var)
    se = sd / math.sqrt(n)
    t_crit = 2.045 if (n - 1) >= 29 else 2.131
    return {
        'n': n, 'mean': mean, 'sd': sd, 't': mean / se if se > 0 else 0.0,
        'ci_half': t_crit * se, 't_crit': t_crit,
    }


def run_configs_and_analyze():
    for scn in SCENARIOS:
        print(f"\n{'='*84}")
        print(f"FIXED-COHORT EVENT METRIC — scenario: {scn}")
        print(f"{'='*84}")

        pair_diffs = []
        rows_out = []

        for seed in SEEDS:
            # Reload to force sim to pick up the new SEED and SCENARIO
            reload_sim_chain()
            import config as _cfg
            _cfg.SEED = seed
            import scenarios as _scn
            _scn.SCENARIO = scn

            # Now import sim fresh; it grabs SEED and reads scenarios.SCENARIO
            import sim

            print(f"  seed {seed}: running...", end='', flush=True)
            with contextlib.redirect_stdout(io.StringIO()):
                sim.run(publish_to_mqtt=False, method="mrhof")
                sim.run(publish_to_mqtt=False, method="predictive")

            from logging_utils import DATA_DIR
            from traffic import FLOOD_LEAD_TIME_S

            TARGET = _scn.DEGRADE_TARGET
            EVENT_START = _scn.DEGRADE_START_S - FLOOD_LEAD_TIME_S
            EVENT_END = _scn.DEGRADE_END_S

            cohort = initial_subtree(seed)
            m_path = os.path.join(DATA_DIR, f"{scn}_mrhof_seed{seed}_messages.csv")
            p_path = os.path.join(DATA_DIR, f"{scn}_predictive_seed{seed}_messages.csv")

            m_elig, m_miss = event_alarms(m_path, cohort, EVENT_START, EVENT_END)
            p_elig, p_miss = event_alarms(p_path, cohort, EVENT_START, EVENT_END)

            if m_elig == 0 or p_elig == 0:
                print(f" skipped (m_elig={m_elig}, p_elig={p_elig})")
                continue

            m_rate = m_miss / m_elig
            p_rate = p_miss / p_elig
            diff = p_rate - m_rate
            pair_diffs.append(diff)
            rows_out.append((seed, len(cohort), m_elig, m_miss, m_rate,
                             p_elig, p_miss, p_rate, diff))
            print(f" cohort={len(cohort):>2}  "
                  f"m={m_miss}/{m_elig}  p={p_miss}/{p_elig}  "
                  f"diff={diff*100:+.2f}pp")

        # Summary table
        print()
        print(f"  {'seed':>4} {'coh':>4} {'m_e':>4} {'m_m':>4} {'m_rate':>7} "
              f"{'p_e':>4} {'p_m':>4} {'p_rate':>7} {'diff pp':>8}")
        print("  " + "-" * 66)
        for r in rows_out:
            seed, csize, me, mm, mr, pe, pm, pr, d = r
            print(f"  {seed:>4} {csize:>4} {me:>4} {mm:>4} {mr*100:>6.1f}% "
                  f"{pe:>4} {pm:>4} {pr*100:>6.1f}% {d*100:>+7.2f}")

        if pair_diffs:
            r = paired_test(pair_diffs)
            lo = (r['mean'] - r['ci_half']) * 100
            hi = (r['mean'] + r['ci_half']) * 100
            print(f"\n  Paired result across {r['n']} seeds (predictive − MRHOF):")
            print(f"    Mean:      {r['mean']*100:+.2f} pp")
            print(f"    95% CI:    [{lo:+.2f}, {hi:+.2f}] pp")
            print(f"    t-stat:    {r['t']:.2f}   (t_crit={r['t_crit']:.3f})")
            sig = 'YES' if abs(r['t']) > r['t_crit'] else 'no'
            print(f"    Significant at p<0.05: {sig}")


if __name__ == '__main__':
    run_configs_and_analyze()