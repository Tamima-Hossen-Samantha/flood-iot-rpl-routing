"""
diagnose_decisions.py - Does the fixed predictive forecast reach switching decisions?

Runs seed 42, single-link scenario, predictive method once (no MQTT) and
analyzes the decision log for sensor 17 (the degradation target).

Produces counts of:
  - Predictive signal fires vs measured MRHOF would-fire
  - First-fire times for each signal
  - Switch outcomes (SWITCH vs STAY, by reason)
  - Urgency distribution
  - Cross-reference with alarm delivery outcomes
"""

import csv
import os
import sys
from collections import Counter

# Ensure src/ is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Mutate config and scenarios BEFORE importing sim so sim picks up the values
import config
config.SEED = 42

import scenarios
scenarios.SCENARIO = "single-link"

import sim
from logging_utils import DATA_DIR

TARGET_SENSOR = scenarios.DEGRADE_TARGET  # 17
WIN_START = scenarios.DEGRADE_START_S
WIN_END = scenarios.DEGRADE_END_S

print(f"Running seed 42, single-link scenario, predictive method (no MQTT)...")
print(f"Target sensor: {TARGET_SENSOR}")
print(f"Degradation window: t={WIN_START}..{WIN_END}")
print()

sim.run(publish_to_mqtt=False, method="predictive")

# Locate CSVs
tag = f"single-link_predictive_seed{config.SEED}"
dec_path = os.path.join(DATA_DIR, f"{tag}_predictive_decisions.csv")
msg_path = os.path.join(DATA_DIR, f"{tag}_messages.csv")
switch_path = os.path.join(DATA_DIR, f"{tag}_switches.csv")

if not os.path.exists(dec_path):
    print(f"\nERROR: {dec_path} not found. Did the sim run?")
    sys.exit(1)

print()
print("=" * 72)
print(f"ANALYSIS - sensor {TARGET_SENSOR}, single-link scenario")
print("=" * 72)

# -----------------------------------------------------------------------------
# Load decisions for target sensor
# -----------------------------------------------------------------------------
decisions = []
with open(dec_path, newline='', encoding='utf-8') as f:
    r = csv.DictReader(f)
    for row in r:
        if int(row['node']) == TARGET_SENSOR:
            decisions.append(row)

print(f"\nTotal decisions logged for sensor {TARGET_SENSOR}: {len(decisions)}")

if not decisions:
    print("No decisions logged for the target sensor. Exiting.")
    sys.exit(0)

# Count by reason
reasons = Counter(row['reason'] for row in decisions)
print(f"\nDecision reasons breakdown:")
for reason in ['no_signal', 'measured_mrhof', 'predicted_benefit', 'both_signals']:
    count = reasons.get(reason, 0)
    pct = 100 * count / len(decisions)
    print(f"  {reason:22s} {count:4d} ({pct:5.1f}%)")

# Count actions
actions = Counter(row['decision'] for row in decisions)
print(f"\nActions taken:")
for action in ['STAY', 'SWITCH']:
    count = actions.get(action, 0)
    print(f"  {action:22s} {count:4d}")

# -----------------------------------------------------------------------------
# First-fire times
# -----------------------------------------------------------------------------
pred_fires = [row for row in decisions
              if row['reason'] in ('predicted_benefit', 'both_signals')]
mrhof_would_fires = [row for row in decisions
                     if row.get('measured_hysteresis_would_fire') == 'yes']

print(f"\nFirst-fire times:")
if pred_fires:
    print(f"  Predicted signal first fired at t={float(pred_fires[0]['time_s']):.1f}s")
else:
    print(f"  Predicted signal NEVER fired.")

if mrhof_would_fires:
    print(f"  Measured hysteresis would first fire at t={float(mrhof_would_fires[0]['time_s']):.1f}s")
else:
    print(f"  Measured hysteresis would NEVER have fired.")

if pred_fires and mrhof_would_fires:
    dt = float(mrhof_would_fires[0]['time_s']) - float(pred_fires[0]['time_s'])
    if dt > 0:
        print(f"  --> Predictive fired {dt:.1f}s earlier than measured MRHOF.")
    elif dt < 0:
        print(f"  --> Predictive fired {-dt:.1f}s LATER than measured MRHOF.")
    else:
        print(f"  --> Both fired at the same time.")

# -----------------------------------------------------------------------------
# Degradation window analysis
# -----------------------------------------------------------------------------
win_decisions = [row for row in decisions
                 if WIN_START <= float(row['time_s']) <= WIN_END]
print(f"\nDuring degradation window (t={WIN_START}..{WIN_END}):")
print(f"  Decisions evaluated: {len(win_decisions)}")
win_pred_fires = sum(1 for row in win_decisions
                     if row['reason'] in ('predicted_benefit', 'both_signals'))
win_mrhof_would = sum(1 for row in win_decisions
                      if row.get('measured_hysteresis_would_fire') == 'yes')
win_switches = sum(1 for row in win_decisions if row['decision'] == 'SWITCH')
print(f"  Predicted signal fired: {win_pred_fires}")
print(f"  Measured hysteresis would have fired: {win_mrhof_would}")
print(f"  Switches executed: {win_switches}")

# Urgency distribution in window
if win_decisions:
    urgencies = [float(row['urgency']) for row in win_decisions]
    print(f"\nUrgency in window:")
    print(f"  Min: {min(urgencies):.2f}  Mean: {sum(urgencies)/len(urgencies):.2f}"
          f"  Max: {max(urgencies):.2f}")
    danger = sum(1 for u in urgencies if u >= 0.9)
    warning = sum(1 for u in urgencies if 0.4 <= u < 0.9)
    normal = sum(1 for u in urgencies if u < 0.4)
    print(f"  NORMAL: {normal}   WARNING: {warning}   DANGER: {danger}")

# Net benefit when pred fires
if pred_fires:
    nets = [float(row['net']) for row in pred_fires]
    print(f"\nNet benefit when predictive signal fires:")
    print(f"  Min: {min(nets):.3f}  Mean: {sum(nets)/len(nets):.3f}"
          f"  Max: {max(nets):.3f}")

# -----------------------------------------------------------------------------
# Actual switches executed by sensor 17
# -----------------------------------------------------------------------------
if os.path.exists(switch_path):
    switches = []
    with open(switch_path, newline='', encoding='utf-8') as f:
        r = csv.DictReader(f)
        for row in r:
            if int(row['node']) == TARGET_SENSOR:
                switches.append(row)
    print(f"\nActual switches executed by sensor {TARGET_SENSOR}: {len(switches)}")
    for sw in switches[:15]:
        print(f"  t={float(sw['time_s']):6.1f}  "
              f"{sw['old_parent']:>3} -> {sw['new_parent']:>3}  "
              f"improvement={sw.get('improvement', '?')}  "
              f"reason={sw.get('reason', '?')}")

# -----------------------------------------------------------------------------
# Alarm outcomes for sensor 17
# -----------------------------------------------------------------------------
if os.path.exists(msg_path):
    alarms = []
    with open(msg_path, newline='', encoding='utf-8') as f:
        r = csv.DictReader(f)
        for row in r:
            if row['msg_type'] == 'alarm' and int(row['sensor_id']) == TARGET_SENSOR:
                alarms.append(row)

    if alarms:
        statuses = Counter(row['status'] for row in alarms)
        print(f"\nAlarms generated by sensor {TARGET_SENSOR}: {len(alarms)}")
        for status in ['on_time', 'late', 'dropped', 'lost', 'delivered']:
            count = statuses.get(status, 0)
            if count:
                print(f"  {status}: {count}")

        # Alarms in window
        win_alarms = [row for row in alarms
                      if WIN_START <= float(row['generated_at_s']) <= WIN_END]
        win_statuses = Counter(row['status'] for row in win_alarms)
        print(f"\nAlarms from sensor {TARGET_SENSOR} generated during window:"
              f" {len(win_alarms)}")
        for status in ['on_time', 'late', 'dropped', 'lost', 'delivered']:
            count = win_statuses.get(status, 0)
            if count:
                print(f"  {status}: {count}")
    else:
        print(f"\nNo alarms generated by sensor {TARGET_SENSOR}.")