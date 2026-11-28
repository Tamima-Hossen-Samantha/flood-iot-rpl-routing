"""Persistence ablation: does the EARLY switch come from prediction, or
from urgency-weighted cost reduction alone?

Runs the same controlled two-route topology twice with a PredictiveRouter
variant where predicted_etx == measured_etx (persistence). Keeps urgency,
cost formula, and decision rule identical. If this still switches at
t ~ 110, then urgency+cost-reduction alone explains the early switch; the
slope-based forecast is not the active ingredient.
"""

import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from network import Node
from routing import Router
from routing_predictive import PredictiveRouter


class PersistenceRouter(PredictiveRouter):
    """Same as PredictiveRouter but with no forecast - predicted = measured."""
    def predicted_etx(self, node_id, neighbor_id):
        from config import INITIAL_LINK_ETX
        return self.measured_etx[node_id].get(neighbor_id, INITIAL_LINK_ETX)


class StubBattery:
    def __init__(self):
        self.dead_sensors = set()
    def drain(self, *args, **kwargs):
        pass


class StubEnv:
    def __init__(self):
        self.now = 0.0


# --- Fixed topology (same as controlled_mechanism_test.py) ---
def make_topology():
    gateway = Node(node_id=0, x=0.0, y=0.0, is_gateway=True)
    parent_a = Node(node_id=1, x=30.0, y=0.0)
    parent_b = Node(node_id=2, x=-30.0, y=0.0)
    sensor_17 = Node(node_id=17, x=0.0, y=30.0)
    gateway.neighbors = [1, 2]
    parent_a.neighbors = [0, 17]
    parent_b.neighbors = [0, 17]
    sensor_17.neighbors = [1, 2]
    return [gateway, parent_a, parent_b, sensor_17]


INITIAL_DODAG = {
    0: {"parent": None, "rank": 0.0},
    1: {"parent": 0, "rank": 1.2},
    2: {"parent": 0, "rank": 2.0},
    17: {"parent": 1, "rank": 2.4},
}


def true_etx_a(t):
    if t < 60: return 1.2
    if t < 180: return 1.2 + (t - 60) / 120.0 * (6.0 - 1.2)
    return 6.0


def true_etx_b(t):
    return 2.0


def run_scenario(router_cls, label):
    nodes = make_topology()
    by_id = {n.node_id: n for n in nodes}
    rng = random.Random(42)
    battery = StubBattery()
    router = router_cls(nodes, by_id, INITIAL_DODAG, rng, battery)
    router.env = StubEnv()
    router.measured_etx[17] = {1: 1.2, 2: 2.0}
    if hasattr(router, 'etx_history'):
        router.etx_history[17] = {1: [(0.0, 1.2)], 2: [(0.0, 2.0)]}

    first_switch = None
    for t in range(0, 301):
        if t == 70: router.sensor_state[17] = "WARNING"
        if t == 100: router.sensor_state[17] = "DANGER"
        router.env.now = t

        if t > 0 and t % 15 == 0:
            for nb, true_fn in [(1, true_etx_a), (2, true_etx_b)]:
                noise = 1.0 + (rng.random() - 0.5) * 0.2
                sample = true_fn(t) * noise
                router.update_measured_etx(17, nb, sample, True)

        if t % 10 == 0:
            old_p = router.parent.get(17)
            new_p = router.choose_parent(17)
            if new_p != old_p:
                router.parent[17] = new_p
                if first_switch is None:
                    first_switch = (t, old_p, new_p)
            if new_p is not None:
                link = router.measured_etx[17].get(new_p, 2.0)
                router.rank[17] = link + router.rank.get(new_p, math.inf)

    print(f"{label:25s} first switch: "
          f"{'t=' + str(first_switch[0]) + 's (' + str(first_switch[1]) + ' -> ' + str(first_switch[2]) + ')' if first_switch else 'never'}")
    return first_switch


print("=" * 78)
print("PERSISTENCE ABLATION")
print("Same topology, urgency, decision rule. Only predicted_etx differs.")
print("=" * 78)
print()

predictive_switch = run_scenario(PredictiveRouter, "Full predictive (slope)")
persistence_switch = run_scenario(PersistenceRouter, "Persistence (no slope)")

print()
if predictive_switch and persistence_switch:
    diff = persistence_switch[0] - predictive_switch[0]
    if diff > 0:
        print(f"==> Prediction contributes {diff}s of the early switch.")
        print(f"    Urgency+cost-reduction alone would fire at t={persistence_switch[0]}.")
        print(f"    Slope forecasting pulls it earlier to t={predictive_switch[0]}.")
    elif diff == 0:
        print(f"==> Prediction is NOT the driver. Urgency alone explains the switch.")
        print(f"    Both configurations fire at t={predictive_switch[0]}.")
    else:
        print(f"==> Prediction DELAYS the switch (unexpected).")