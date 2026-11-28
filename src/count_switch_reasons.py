"""Count how many switches each mechanism actually produced."""
import csv, os, collections

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")

for scenario in ["stable", "single-link", "all-links", "sensor-death"]:
    path = os.path.join(DATA_DIR, f"{scenario}_predictive_seed42_predictive_decisions.csv")
    if not os.path.exists(path):
        print(f"[skip] {scenario}: no file")
        continue
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    switches = [r for r in rows if r["decision"] == "SWITCH"]
    reasons = collections.Counter(r["reason"] for r in switches)
    stays = [r for r in rows if r["decision"] == "STAY"]
    stay_reasons = collections.Counter(r["reason"] for r in stays)
    print(f"\n=== {scenario} ===")
    print(f"  Total decisions: {len(rows)}")
    print(f"  SWITCH:")
    for k, v in reasons.most_common():
        print(f"    {k}: {v}")
    print(f"  STAY:")
    for k, v in stay_reasons.most_common():
        print(f"    {k}: {v}")