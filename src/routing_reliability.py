"""EXPLORATORY comparison — not a contribution of this project.

ReliabilityRouter: MRHOF-style parent selection whose path metric is the sum of
per-hop -log q(ETX), with q(e) = 1 - (1 - 1/e)^MAX_ATTEMPTS the probability a hop
delivers within the retry limit. Minimising the sum maximises the product of
estimated hop-delivery probabilities, instead of minimising total ETX.

Why it is here: development-seed oracle diagnostics (seeds 42-71) showed that a
min-total-ETX objective leaves delivery headroom under capped retries, e.g.
one ETX-3 hop delivers 80.2% while two ETX-1.6 hops (total 3.2) deliver 96.1%.
This router measures how much of that headroom an implementable rule obtains.
The idea of reliability/delivery-probability routing metrics is not claimed as new.

Information model (same idealisation as the MRHOF and predictive routers here):
  - Each node uses only ITS OWN EWMA link estimates (data + probe outcomes).
  - Each node reads each neighbour's ADVERTISED path weight, `adv_weight`. A
    neighbour updates its advertisement at its own 10 s evaluation; nodes are
    evaluated in ascending advertised weight, so a node sees values from the
    current round for neighbours evaluated earlier, otherwise from the
    previous round. MRHOF's `rank` is exchanged the same way in this simulator.
  - In RPL this weight would travel in the DIO metric container in place of
    (or beside) rank. No extra control messages are modelled beyond the DIO
    burst charged on a parent switch, exactly as for the other methods.
  - Loop avoidance: a node only considers neighbours advertising a strictly
    smaller weight than its own (plus its current parent).

RELIABILITY_HYSTERESIS 0.05 (in -log units, about a 5% relative improvement
in end-to-end delivery probability) was set once before any result and has not
been tuned.
"""

from __future__ import annotations

import math

from config import (INITIAL_LINK_ETX, MAX_ATTEMPTS, DIO_BURST_SIZE, DIO_COST,
                    MRHOF_CHECK_INTERVAL_S)
from routing import Router

RELIABILITY_HYSTERESIS = 0.05


def hop_weight(etx: float) -> float:
    q = 1.0 - (1.0 - 1.0 / max(etx, 1.0)) ** MAX_ATTEMPTS
    return -math.log(max(q, 1e-12))


class ReliabilityRouter(Router):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.adv_weight: dict[int, float] = {}

    def _w(self, nid: int, nb: int) -> float:
        return hop_weight(self.measured_etx[nid].get(nb, INITIAL_LINK_ETX))

    def _init_weights(self):
        for nid in sorted(self.by_id, key=lambda n: self.rank.get(n, math.inf)):
            p = self.parent.get(nid)
            if self.by_id[nid].is_gateway:
                self.adv_weight[nid] = 0.0
            elif p is not None:
                self.adv_weight[nid] = self._w(nid, p) + self.adv_weight.get(p, math.inf)

    def choose_parent(self, node_id: int):
        node = self.by_id[node_id]
        if node.is_gateway:
            return None
        current = self.parent.get(node_id)
        mine = self.adv_weight.get(node_id, math.inf)
        cands = []
        for nb in node.neighbors:
            if nb in self.unreachable[node_id]:
                continue
            nb_w = self.adv_weight.get(nb, math.inf)
            if nb_w >= mine and nb != current:
                continue
            cands.append((self._w(node_id, nb) + nb_w, nb))
        if not cands:
            return current
        best_cost, best = min(cands)
        if current is None:
            return best
        if best == current:
            return current
        cur_cost = self._w(node_id, current) + self.adv_weight.get(current, math.inf)
        if cur_cost - best_cost >= RELIABILITY_HYSTERESIS:
            return best
        return current

    def mrhof_process(self):
        self._init_weights()
        while True:
            yield self.env.timeout(MRHOF_CHECK_INTERVAL_S)
            for nid in sorted(self.by_id, key=lambda n: self.adv_weight.get(n, math.inf)):
                if self.by_id[nid].is_gateway or nid in self.battery.dead_sensors:
                    continue
                old = self.parent.get(nid)
                new = self.choose_parent(nid)
                if new != old:
                    old_c = (self._w(nid, old) + self.adv_weight.get(old, math.inf)
                             if old is not None else math.inf)
                    new_c = self._w(nid, new) + self.adv_weight.get(new, math.inf)
                    self.log_switch(nid, old, new, old_c, new_c, "reliability")
                    self.parent[nid] = new
                    self.switches_per_sensor[nid] += 1
                    self.total_switches += 1
                    self.dio_sent += DIO_BURST_SIZE
                    self.battery.drain(nid, DIO_BURST_SIZE * DIO_COST, "DIO burst")
                p = self.parent.get(nid)
                if p is not None:
                    self.adv_weight[nid] = self._w(nid, p) + self.adv_weight.get(p, math.inf)
                    # rank kept as total ETX for logging/eligibility of other code paths
                    self.rank[nid] = (self.measured_etx[nid].get(p, INITIAL_LINK_ETX)
                                      + self.rank.get(p, math.inf))
            bad = self.verify_loop_free()
            if bad:
                self.loop_warnings.append(f"[t={self.env.now:.1f}s] broken chains at {bad}")
