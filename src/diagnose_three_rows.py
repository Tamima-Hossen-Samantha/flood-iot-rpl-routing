"""Prints sensor 17 decision rows at t=60/70/80 for predictive, then runs
MRHOF on the same config, and compares alarm miss and switch timing."""

import csv
import importlib
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
config.SEED = 42
import scenarios
scenarios.SCENARIO = "single-link"

import sim
from logging_utils import DATA_DIR

TARGET = scenarios.DEGRADE_TARGET

print("=" * 72)
print("RUN 1: PREDICTIVE")
print("=" * 72)
sim.run(publish_to_mqtt=False, method="predictive")

tag_p = f"single-link_predictive_seed{config.SEED}"
dec_p = os.path.join(DATA_DIR, f"{tag_p}_predictive_decisions.csv")
msg_p = os.path.join(DATA_DIR, f"{tag_p}_messages.csv")
sw_p = os.path.join(DATA_DIR, f"{tag_p}_switches.csv")

print()
print("=" * 72)
print(f"PREDICTIVE: sensor {TARGET} decision rows at t ~= 60, 70, 80")
print("=" * 72)

with open(dec_p, newline='', encoding='utf-8') as f:
    r = csv.DictReader(f)
    rows = [row for row in r if int(row['node']) == TARGET]

# Relevant columns to print
cols = ['time_s', 'current_parent', 'evaluated_cand',
        'meas_etx_current', 'meas_etx_cand',
        'pred_etx_current', 'pred_etx_cand',
        'urgency', 'benefit', 'cost', 'net',
        'decision', 'reason', 'measured_hysteresis_would_fire']

target_times = [60.0, 70.0, 80.0]
for tt in target_times:
    matching = [r for r in rows if abs(float(r['time_s']) - tt) < 0.01]
    if not matching:
        print(f"\n  No decision logged at t={tt}")
        continue
    r = matching[0]
    print(f"\n  t={r['time_s']}:")
    for c in cols:
        if c != 'time_s':
            print(f"    {c:35s} {r.get(c, '?')}")

# Reset modules for a clean MRHOF run
for modname in list(sys.modules.keys()):
    if modname in ('sim', 'routing_predictive', 'routing', 'traffic',
                   'probing', 'battery', 'network', 'dodag',
                   'logging_utils'):
        del sys.modules[modname]

# Re-mutate config/scenarios (they're intact) and re-import sim fresh
import sim as sim2

print()
print("=" * 72)
print("RUN 2: MRHOF (same seed, same scenario)")
print("=" * 72)
sim2.run(publish_to_mqtt=False, method="mrhof")

tag_m = f"single-link_mrhof_seed{config.SEED}"
msg_m = os.path.join(DATA_DIR, f"{tag_m}_messages.csv")
sw_m = os.path.join(DATA_DIR, f"{tag_m}_switches.csv")

# Compare alarm outcomes for both methods
def alarm_summary(path):
    with open(path, newline='', encoding='utf-8') as f:
        rows = [r for r in csv.DictReader(f) if r['msg_type'] == 'alarm']
    total = len(rows)
    sens17 = [r for r in rows if int(r['sensor_id']) == TARGET]
    sens17_in_window = [r for r in sens17
                        if 60.0 <= float(r['generated_at_s']) <= 180.0]
    status_all = Counter(r['status'] for r in rows)
    status_17 = Counter(r['status'] for r in sens17)
    status_17w = Counter(r['status'] for r in sens17_in_window)
    return {
        'total': total,
        'all_status': status_all,
        'sens17_count': len(sens17),
        'sens17_status': status_17,
        'sens17_in_window_count': len(sens17_in_window),
        'sens17_in_window_status': status_17w,
    }

def switches_17(path):
    with open(path, newline='', encoding='utf-8') as f:
        rows = [r for r in csv.DictReader(f) if int(r['node']) == TARGET]
    return rows

print()
print("=" * 72)
print("COMPARISON: predictive vs MRHOF on seed 42, single-link")
print("=" * 72)

for label, msg_path, sw_path in [
    ("PREDICTIVE", msg_p, sw_p),
    ("MRHOF     ", msg_m, sw_m),
]:
    s = alarm_summary(msg_path)
    sw = switches_17(sw_path)
    print(f"\n  {label}:")
    print(f"    Total alarms: {s['total']}, status: {dict(s['all_status'])}")
    print(f"    Sensor {TARGET} alarms: {s['sens17_count']}, "
          f"status: {dict(s['sens17_status'])}")
    print(f"    Sensor {TARGET} alarms in window: {s['sens17_in_window_count']}, "
          f"status: {dict(s['sens17_in_window_status'])}")
    print(f"    Sensor {TARGET} switches: {len(sw)}")
    for x in sw[:10]:
        print(f"      t={float(x['time_s']):6.1f}  "
              f"{x['old_parent']:>3} -> {x['new_parent']:>3}  "
              f"improvement={x.get('improvement','?')}  "
              f"reason={x.get('reason','?')}")