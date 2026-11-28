"""Comparison baselines from the original proposal (project_prompt.md).

B3  ReactiveRouter   "Reactive threshold rule (switch when loss > X% with minimum dwell)."
B4  TrendRouter      "RL-Probe style (... ETX trend triggers immediate re-check and switch
                      to best candidate, no cost rule)."  This simulator has no RSSI, so
                      only the ETX-trend trigger is implemented.

Parameter values were fixed on 2026-11-28 BEFORE any baseline results were
seen, from the following reasoning (not tuned on any seeds):
  - REACTIVE_LOSS_THRESHOLD 0.20: per-hop loss (1-1/ETX)^4 = 0.20 at ETX ~3.0,
    the ETX of a link at full radio range under the distance model.
  - REACTIVE_MIN_DWELL_S 30: three MRHOF evaluation periods.
  - TREND_SLOPE_THRESHOLD 0.02 ETX/s: +0.6 ETX over the 30 s horizon used by
    the predictive method, i.e. the same order as a 4x ramp over 120 s on a
    link of ETX ~1.5 (0.0375 ETX/s), so the trigger fires during the designed
    degradation but not on noise around a flat link.
Both use the same eligibility (lower rank, not locally unreachable), the same
measured-ETX estimator, the same probing, and the same 10 s evaluation timer as
MRHOF and the predictive method.
"""

from __future__ import annotations

import math

from config import INITIAL_LINK_ETX, MAX_ATTEMPTS
from routing import Router
from routing_predictive import PredictiveRouter

REACTIVE_LOSS_THRESHOLD = 0.20
REACTIVE_MIN_DWELL_S = 30.0
TREND_SLOPE_THRESHOLD = 0.02


def hop_loss(etx: float) -> float:
    """Per-hop loss after MAX_ATTEMPTS tries, same model as the predictive method."""
    return max(0.0, 1.0 - 1.0 / max(etx, 1.0)) ** MAX_ATTEMPTS


def _eligible(router: Router, node_id: int):
    """(path_cost, neighbour) for every eligible candidate, same rule as MRHOF."""
    node = router.by_id[node_id]
    current = router.parent.get(node_id)
    my_rank = router.rank.get(node_id, math.inf)
    out = []
    for nb in node.neighbors:
        if nb in router.unreachable[node_id]:
            continue
        nb_rank = router.rank.get(nb, math.inf)
        if nb_rank >= my_rank and nb != current:
            continue
        out.append((router.measured_etx[node_id].get(nb, INITIAL_LINK_ETX) + nb_rank, nb))
    return out


class ReactiveRouter(Router):
    """B3: switch to the best measured candidate as soon as the current link's
    loss exceeds REACTIVE_LOSS_THRESHOLD and the minimum dwell has elapsed.
    No hysteresis, no prediction, no urgency."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.last_switch: dict[int, float] = {}

    def choose_parent(self, node_id: int):
        if self.by_id[node_id].is_gateway:
            return None
        current = self.parent.get(node_id)
        cands = _eligible(self, node_id)
        if not cands:
            return current
        best_cost, best = min(cands)
        if current is None:
            return best
        if best == current:
            return current
        now = self.env.now if self.env else 0.0
        if now - self.last_switch.get(node_id, -math.inf) < REACTIVE_MIN_DWELL_S:
            return current
        cur_etx = self.measured_etx[node_id].get(current, INITIAL_LINK_ETX)
        cur_cost = cur_etx + self.rank.get(current, math.inf)
        if hop_loss(cur_etx) > REACTIVE_LOSS_THRESHOLD and best_cost < cur_cost:
            self.last_switch[node_id] = now
            return best
        return current


class TrendRouter(PredictiveRouter):
    """B4: if the current parent's measured-ETX slope (same 45 s least-squares
    window and maturity rule as the predictive method) exceeds
    TREND_SLOPE_THRESHOLD, switch immediately to the best measured candidate
    that is cheaper than the current parent. Otherwise behave as MRHOF.
    No cost rule, no urgency, no forecast horizon."""

    def slope(self, node_id: int, nb: int) -> float | None:
        if not self._history_is_mature(node_id, nb):
            return None
        h = self.etx_history[node_id][nb]
        n = len(h)
        xm = sum(p[0] for p in h) / n
        ym = sum(p[1] for p in h) / n
        den = sum((p[0] - xm) ** 2 for p in h)
        if den <= 0:
            return None
        return sum((p[0] - xm) * (p[1] - ym) for p in h) / den

    def choose_parent(self, node_id: int):
        current = self.parent.get(node_id)
        if current is not None and not self.by_id[node_id].is_gateway:
            s = self.slope(node_id, current)
            if s is not None and s > TREND_SLOPE_THRESHOLD:
                cands = _eligible(self, node_id)
                if cands:
                    best_cost, best = min(cands)
                    cur_cost = (self.measured_etx[node_id].get(current, INITIAL_LINK_ETX)
                                + self.rank.get(current, math.inf))
                    if best != current and best_cost < cur_cost:
                        return best
        return Router.choose_parent(self, node_id)


# ---------------------------------------------------------------------------
# B2: tuned MRHOF. Identical to Router except the switch threshold.
# The value is selected by src/tune_mrhof.py on DEVELOPMENT seeds 42-71 only,
# from the pre-declared grid {0.5, 1.0, 1.5}, using the primary development
# metric (fixed-cohort event-window miss rate, single-link, 60 s readings);
# exact ties broken by fewer parent switches. Frozen before held-out seeds.
# ---------------------------------------------------------------------------
MRHOF_TUNING_GRID = (0.5, 1.0, 1.5)
MRHOF_TUNED_HYSTERESIS = 0.5   # FROZEN 2026-11-28 from tune_mrhof.py (dev seeds 42-71). Edge of grid; see plan.


class TunedMRHOF(Router):
    hysteresis = MRHOF_TUNED_HYSTERESIS


def mrhof_with_threshold(value: float) -> type:
    """MRHOF class with a given threshold (used only by the tuning sweep)."""
    return type(f"MRHOF_h{value:g}", (Router,), {"hysteresis": float(value)})
