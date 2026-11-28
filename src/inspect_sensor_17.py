"""What did sensor 17 do between 60s and 180s under single-link degradation?"""
import csv, os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
SCENARIO = "single-link"

decisions = []
with open(os.path.join(DATA_DIR, f"{SCENARIO}_predictive_seed42_predictive_decisions.csv"),
          newline="", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if r["node"] == "17" and 60.0 <= float(r["time_s"]) <= 180.0:
            decisions.append(r)

switches = []
with open(os.path.join(DATA_DIR, f"{SCENARIO}_predictive_seed42_switches.csv"),
          newline="", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if r["node"] == "17" and 60.0 <= float(r["time_s"]) <= 180.0:
            switches.append(r)

print("SWITCHES by node 17 during degradation window:")
for s in switches:
    print(f"  t={s['time_s']}: {s['old_parent']} -> {s['new_parent']}  "
          f"old={s['old_link_etx']} new={s['new_link_etx']}  imp={s['improvement']}  {s['reason']}")
print("\nDECISIONS by node 17 during degradation window:")
for d in decisions:
    print(f"  t={d['time_s']}: {d['current_parent']} -> cand {d.get('target', d.get('candidate','?'))}  "
          f"meas_cur={d.get('meas_cost_current','?')} meas_cand={d.get('meas_cost_target','?')}  "
          f"pred_cur={d.get('pred_cost_current','?')} pred_cand={d.get('pred_cost_target','?')}  "
          f"net={d['net']}  urg={d['urgency']}  -> {d['decision']} ({d['reason']})")