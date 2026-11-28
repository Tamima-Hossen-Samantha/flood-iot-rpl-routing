"""For each alarm that MRHOF delivered but predictive lost, inspect switches at
every node on the predictive failure path, within the window before the alarm.

This answers whether a recent switch at a relay (not just the source) caused
the drop.
"""

import csv
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
SCENARIO = "single-link"
LOOKBACK_S = 60.0
DECISION_LOOKBACK_S = 30.0


def load_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def extract_failing_node(pred_path: str, drop_reason: str) -> str | None:
    """From a path like '19 -> 25 -> 22 -> 24' and a reason 'link X->Y failed...',
    pull the X. If reason doesn't parse, fall back to the last hop in the path."""
    if "link " in drop_reason:
        try:
            rest = drop_reason.split("link ", 1)[1]
            x = rest.split("->", 1)[0].strip()
            return x
        except Exception:
            pass
    hops = pred_path.split(" -> ")
    return hops[-1] if hops else None


def main():
    mrhof = {m["msg_id"]: m for m in load_csv(
        os.path.join(DATA_DIR, f"{SCENARIO}_mrhof_seed42_messages.csv"))
        if m["msg_type"] == "alarm"}
    pred = {m["msg_id"]: m for m in load_csv(
        os.path.join(DATA_DIR, f"{SCENARIO}_predictive_seed42_messages.csv"))
        if m["msg_type"] == "alarm"}
    switches = load_csv(os.path.join(DATA_DIR, f"{SCENARIO}_predictive_seed42_switches.csv"))
    decisions = load_csv(os.path.join(DATA_DIR, f"{SCENARIO}_predictive_seed42_predictive_decisions.csv"))

    regressions = [
        (mid, mrhof[mid], pred[mid])
        for mid in mrhof
        if mid in pred and mrhof[mid]["status"] == "on_time" and pred[mid]["status"] != "on_time"
    ]
    print(f"Total regressions: {len(regressions)}\n")

    improvements = [
        (mid, mrhof[mid], pred[mid])
        for mid in mrhof
        if mid in pred and mrhof[mid]["status"] != "on_time" and pred[mid]["status"] == "on_time"
    ]
    print(f"Total regressions: {len(regressions)}")
    print(f"Total improvements: {len(improvements)}")
    print(f"Net: {len(improvements) - len(regressions)}\n")


    for mid, m, p in regressions:
        src = m["sensor_id"]
        gen = float(m["generated_at_s"])
        failing_node = extract_failing_node(p["path"], p["drop_reason"])

        # All nodes on predictive path
        path_nodes = [n.strip() for n in p["path"].split("->") if n.strip() and not n.startswith("X")]

        print(f"=== {mid} src={src} t={gen:.1f}s ===")
        print(f"  MRHOF path: {m['path']}")
        print(f"  Pred path:  {p['path']}")
        print(f"  Pred reason: {p['drop_reason']}")
        print(f"  Failing transmitter: node {failing_node}")

        # For each node on the path, show recent switches and decisions
        for nid in path_nodes:
            sw_for_node = [sw for sw in switches
                           if sw["node"] == nid and (gen - LOOKBACK_S) <= float(sw["time_s"]) <= gen]
            dec_for_node = [d for d in decisions
                            if d["node"] == nid and (gen - DECISION_LOOKBACK_S) <= float(d["time_s"]) <= gen]

            if not sw_for_node and not dec_for_node:
                continue

            marker = " <-- FAILING NODE" if nid == failing_node else ""
            print(f"  Node {nid}{marker}:")
            for sw in sw_for_node:
                print(f"    switch t={float(sw['time_s']):.1f}s: "
                      f"{sw['old_parent']} -> {sw['new_parent']}  "
                      f"old_link={sw['old_link_etx']} new_link={sw['new_link_etx']}  "
                      f"improvement={sw['improvement']}  reason={sw['reason']}")
            for d in dec_for_node:
                if d["decision"] == "SWITCH":
                    print(f"    decision t={float(d['time_s']):.1f}s: SWITCH -> {d.get('target', d.get('candidate', '?'))}  "
                          f"meas_cost: {d.get('meas_cost_current', '?')}->{d.get('meas_cost_target', '?')}  "
                          f"net={d['net']}  urg={d['urgency']}  reason={d['reason']}")
        print()


if __name__ == "__main__":
    main()