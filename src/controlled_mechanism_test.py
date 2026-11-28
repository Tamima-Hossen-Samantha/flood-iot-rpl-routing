"""Controlled two-route mechanism test.

Isolates the predictive mechanism on a minimal 4-node topology where:
  - Sensor 17 has exactly two valid gateway routes (via A, via B)
  - A link degrades on a known schedule
  - B link stays stable
  - Urgency ramps NORMAL -> WARNING -> DANGER on a known schedule
  - Both methods see identical conditions, identical RNG, identical history

Uses the ACTUAL Router and PredictiveRouter classes - no reimplementation.

Mechanism check: does predictive switch earlier than measured MRHOF would?
Outcome check: does the earlier switch improve expected alarm delivery?
"""

import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from network import Node
from routing import Router
from routing_predictive import PredictiveRouter


class StubBattery:
    def __init__(self):
        self.dead_sensors = set()
    def drain(self, *args, **kwargs):
        pass


class StubEnv:
    def __init__(self):
        self.now = 0.0


# --- Fixed topology ---
gateway = Node(node_id=0, x=0.0, y=0.0, is_gateway=True)
parent_a = Node(node_id=1, x=30.0, y=0.0)
parent_b = Node(node_id=2, x=-30.0, y=0.0)
sensor_17 = Node(node_id=17, x=0.0, y=30.0)
gateway.neighbors = [1, 2]
parent_a.neighbors = [0, 17]
parent_b.neighbors = [0, 17]
sensor_17.neighbors = [1, 2]
nodes = [gateway, parent_a, parent_b, sensor_17]
by_id = {n.node_id: n for n in nodes}

initial_dodag = {
    0: {"parent": None, "rank": 0.0},
    1: {"parent": 0, "rank": 1.2},
    2: {"parent": 0, "rank": 2.0},
    17: {"parent": 1, "rank": 2.4},  # initially via A
}

# --- Controlled ETX schedule ---
def true_etx_a(t):
    if t < 60:
        return 1.2
    if t < 180:
        return 1.2 + (t - 60) / 120.0 * (6.0 - 1.2)
    return 6.0


def true_etx_b(t):
    return 2.0


# --- Alarms injected at fixed times during the event ---
ALARM_TIMES = [65, 95, 125, 155]


def p_deliver(etx, attempts=4):
    """P(delivery in `attempts` retries on a link with this ETX)."""
    if etx <= 1.0:
        return 1.0
    return 1.0 - (1.0 - 1.0 / etx) ** attempts


def etx_for_parent(parent_id, t):
    return true_etx_a(t) if parent_id == 1 else true_etx_b(t)


# --- Set up routers ---
rng_m = random.Random(42)
rng_p = random.Random(42)
battery = StubBattery()

mrhof = Router(nodes, by_id, initial_dodag, rng_m, battery)
pred = PredictiveRouter(nodes, by_id, initial_dodag, rng_p, battery)
mrhof.env = StubEnv()
pred.env = StubEnv()

# Clean measurement state
for r in (mrhof, pred):
    r.measured_etx[17] = {1: 1.2, 2: 2.0}
    r.measured_etx.setdefault(0, {})
    r.measured_etx.setdefault(1, {})
    r.measured_etx.setdefault(2, {})
# Seed predictive history
pred.etx_history[17] = {1: [(0.0, 1.2)], 2: [(0.0, 2.0)]}

PROBE_INTERVAL = 15
CHECK_INTERVAL = 10


def apply_probe(router, t, to_node, true_etx_value, rng):
    router.env.now = t
    noise = 1.0 + (rng.random() - 0.5) * 0.2  # +/- 10%
    sample = true_etx_value * noise
    router.update_measured_etx(17, to_node, sample, True)


def tick(router, t):
    router.env.now = t
    old_parent = router.parent.get(17)
    new_parent = router.choose_parent(17)
    switched = (new_parent != old_parent)
    if switched:
        router.parent[17] = new_parent
    if new_parent is not None:
        link = router.measured_etx[17].get(new_parent, 2.0)
        router.rank[17] = link + router.rank.get(new_parent, math.inf)
    return switched


trace = []
first_switch = {"mrhof": None, "pred": None}

for t in range(0, 301):
    # Urgency ramp - simulates flood water rising
    if t == 70:
        pred.sensor_state[17] = "WARNING"
    if t == 100:
        pred.sensor_state[17] = "DANGER"

    # Probing
    if t > 0 and t % PROBE_INTERVAL == 0:
        apply_probe(mrhof, t, 1, true_etx_a(t), rng_m)
        apply_probe(mrhof, t, 2, true_etx_b(t), rng_m)
        apply_probe(pred, t, 1, true_etx_a(t), rng_p)
        apply_probe(pred, t, 2, true_etx_b(t), rng_p)

    # MRHOF check
    if t % CHECK_INTERVAL == 0:
        old_m = mrhof.parent.get(17)
        old_p = pred.parent.get(17)
        sw_m = tick(mrhof, t)
        sw_p = tick(pred, t)
        if sw_m and first_switch["mrhof"] is None:
            first_switch["mrhof"] = (t, old_m, mrhof.parent[17])
        if sw_p and first_switch["pred"] is None:
            first_switch["pred"] = (t, old_p, pred.parent[17])

        trace.append({
            "t": t,
            "mrhof_parent": mrhof.parent[17],
            "pred_parent": pred.parent[17],
            "meas_a": pred.measured_etx[17][1],
            "pred_a": pred.predicted_etx(17, 1),
            "meas_b": pred.measured_etx[17][2],
            "pred_b": pred.predicted_etx(17, 2),
            "urg": pred.urgency(17),
            "true_a": true_etx_a(t),
        })

# --- Report ---
print("=" * 82)
print("CONTROLLED MECHANISM TEST - two-route topology")
print("=" * 82)
print("Topology: sensor 17 <-> parent A <-> gateway, and sensor 17 <-> parent B <-> gateway")
print("A link ETX: ramps 1.2 -> 6.0 over t=60..180")
print("B link ETX: stable at 2.0")
print("Urgency: NORMAL until t=70, WARNING at t=70, DANGER at t=100")
print()

m = first_switch["mrhof"]
p = first_switch["pred"]
print("--- Mechanism check ---")
print(f"MRHOF first switch:      {('t=' + str(m[0]) + 's (' + str(m[1]) + ' -> ' + str(m[2]) + ')') if m else 'never'}")
print(f"Predictive first switch: {('t=' + str(p[0]) + 's (' + str(p[1]) + ' -> ' + str(p[2]) + ')') if p else 'never'}")
if m and p:
    lead = m[0] - p[0]
    if lead > 0:
        print(f"==> Predictive switched {lead}s EARLIER than measured MRHOF.")
    elif lead < 0:
        print(f"==> Predictive switched {-lead}s LATER than measured MRHOF.")
    else:
        print(f"==> Both methods switched at the same time.")

print()
print("--- Decision trace (t=50..200) ---")
print(f"{'t':>4} {'true_A':>7} {'meas_A':>7} {'pred_A':>7} {'meas_B':>7} {'pred_B':>7} "
      f"{'urg':>5} {'MRHOF':>6} {'Pred':>6}")
for row in trace:
    if 50 <= row["t"] <= 200:
        print(f"{row['t']:>4} {row['true_a']:>7.2f} "
              f"{row['meas_a']:>7.2f} {row['pred_a']:>7.2f} "
              f"{row['meas_b']:>7.2f} {row['pred_b']:>7.2f} "
              f"{row['urg']:>5.2f} "
              f"{row['mrhof_parent']:>6} {row['pred_parent']:>6}")

print()
print("--- Outcome check: expected alarm delivery at injected alarm times ---")
print(f"{'alarm t':>8} {'MRHOF par':>10} {'MRHOF ETX':>10} {'P(deliv)':>9} | "
      f"{'Pred par':>9} {'Pred ETX':>9} {'P(deliv)':>9}")

m_total = 0.0
p_total = 0.0
for atime in ALARM_TIMES:
    state = max((row for row in trace if row["t"] <= atime), key=lambda r: r["t"])
    m_par = state["mrhof_parent"]
    p_par = state["pred_parent"]
    m_etx = etx_for_parent(m_par, atime)
    p_etx = etx_for_parent(p_par, atime)
    m_pd = p_deliver(m_etx)
    p_pd = p_deliver(p_etx)
    m_total += m_pd
    p_total += p_pd
    print(f"{atime:>8} {m_par:>10} {m_etx:>10.2f} {m_pd:>9.3f} | "
          f"{p_par:>9} {p_etx:>9.2f} {p_pd:>9.3f}")

print()
print(f"Expected deliveries out of {len(ALARM_TIMES)} injected alarms:")
print(f"  MRHOF:      {m_total:.2f}")
print(f"  Predictive: {p_total:.2f}")
print(f"  Difference: {p_total - m_total:+.2f} (positive = predictive saves)")
print()
print("Interpretation guide:")
print("  Mechanism works if predictive switches earlier AND delivery difference > 0.")
print("  Mechanism inert if predictive never switches earlier OR delivery difference <= 0.")
print("  This is a CONTROLLED illustration, not a generalization across topologies.")