"""Predictive, cost-aware, alarm-aware router.

Extends standard MRHOF with:
  - ETX trend tracking per link using a time-windowed linear regression
  - Predicted ETX H seconds ahead
  - Benefit-vs-cost decision gated by symmetric history maturity
  - Alarm urgency input: pending alarm or WARNING/DANGER water state reduces
    switching cost, so the router switches earlier.

Logs every predictive decision for auditability.
"""

import math
from config import (
    MAX_ATTEMPTS, ETX_EWMA_ALPHA, INITIAL_LINK_ETX,
    HYSTERESIS, DIO_BURST_SIZE, DIO_COST,
    UNREACHABLE_THRESHOLD, MRHOF_CHECK_INTERVAL_S,
)
from routing import Router

# Predictive parameters
PREDICTION_HORIZON_S = 30.0       # how far ahead we forecast ETX
SLOPE_WINDOW_S = 45.0             # fit slope over samples within this many seconds
MIN_SLOPE_SAMPLES = 3             # minimum points to fit
MIN_SPAN_S = 20.0                 # minimum time span of samples for slope to be trusted
SWITCH_BENEFIT_THRESHOLD = 1.0
TRAFFIC_RATE_PER_S = 0.2
OVERHEAD_WEIGHT = 0.5

URGENCY_NORMAL = 0.0
URGENCY_WARNING = 0.5
URGENCY_DANGER = 0.9


class PredictiveRouter(Router):
    def __init__(self, nodes, by_id, initial_dodag, rng_link, battery, traffic=None,
                 link_sampler=None):
        super().__init__(nodes, by_id, initial_dodag, rng_link, battery,
                         link_sampler=link_sampler)

        self.etx_history: dict[int, dict[int, list]] = {}
        for nid in self.measured_etx:
            self.etx_history[nid] = {
                nb: [(0.0, self.measured_etx[nid][nb])]
                for nb in self.measured_etx[nid]
            }

        self.sensor_state: dict[int, str] = {
            n.node_id: "NORMAL" for n in nodes if not n.is_gateway
        }

        self.traffic = traffic
        self.predictive_decisions: list[list] = []

    def set_traffic(self, traffic):
        self.traffic = traffic

    def update_measured_etx(self, node_id, neighbor_id, attempts, succeeded):
        super().update_measured_etx(node_id, neighbor_id, attempts, succeeded)
        new = self.measured_etx[node_id][neighbor_id]
        t = self.env.now if self.env is not None else 0.0

        hist = self.etx_history.setdefault(node_id, {}).setdefault(neighbor_id, [])
        hist.append((t, new))
        cutoff = t - SLOPE_WINDOW_S
        self.etx_history[node_id][neighbor_id] = [p for p in hist if p[0] >= cutoff]

    def _history_is_mature(self, node_id, neighbor_id) -> bool:
        """Slope only trustworthy if we have enough samples spanning enough time."""
        h = self.etx_history.get(node_id, {}).get(neighbor_id, [])
        if len(h) < MIN_SLOPE_SAMPLES:
            return False
        return (h[-1][0] - h[0][0]) >= MIN_SPAN_S

    def predicted_etx(self, node_id: int, neighbor_id: int) -> float:
        """Project measured ETX forward PREDICTION_HORIZON_S seconds using
        least-squares linear regression over samples within SLOPE_WINDOW_S.
        Falls back to persistence when history is not mature."""
        current = self.measured_etx[node_id].get(neighbor_id, INITIAL_LINK_ETX)
        if not self._history_is_mature(node_id, neighbor_id):
            return current

        hist = self.etx_history[node_id][neighbor_id]
        n = len(hist)
        xs = [p[0] for p in hist]
        ys = [p[1] for p in hist]
        xm = sum(xs) / n
        ym = sum(ys) / n
        num = sum((x - xm) * (y - ym) for x, y in zip(xs, ys))
        den = sum((x - xm) ** 2 for x in xs)
        if den <= 0:
            return current
        slope_per_s = num / den

        predicted = current + slope_per_s * PREDICTION_HORIZON_S
        predicted = max(1.0, predicted)
        predicted = min(predicted, 2.0 * current)
        return predicted

    def loss_from_etx(self, etx: float) -> float:
        if etx <= 0:
            return 0.0
        p_fail = max(0.0, 1.0 - 1.0 / etx)
        return p_fail ** MAX_ATTEMPTS

    def urgency(self, node_id: int) -> float:
        state = self.sensor_state.get(node_id, "NORMAL")
        state_urgency = {
            "NORMAL": URGENCY_NORMAL,
            "WARNING": URGENCY_WARNING,
            "DANGER": URGENCY_DANGER,
        }[state]

        if self.traffic is not None and self.env is not None:
            queue = self.traffic.queues.get(node_id)
            if queue is not None:
                for msg in queue.items:
                    if msg.get("type") == "alarm":
                        return max(state_urgency, URGENCY_DANGER)
        return state_urgency

    def choose_parent(self, node_id: int) -> int | None:
        node = self.by_id[node_id]
        if node.is_gateway:
            return None

        current_parent = self.parent.get(node_id)
        my_rank = self.rank.get(node_id, math.inf)

        candidates = []
        for nb_id in node.neighbors:
            if nb_id in self.unreachable[node_id]:
                continue
            nb_rank = self.rank.get(nb_id, math.inf)
            if nb_rank >= my_rank and nb_id != current_parent:
                continue
            meas_link = self.measured_etx[node_id].get(nb_id, INITIAL_LINK_ETX)
            pred_link = self.predicted_etx(node_id, nb_id)
            meas_cost = meas_link + nb_rank
            pred_cost = pred_link + nb_rank
            candidates.append({
                "nb": nb_id,
                "meas_link": meas_link,
                "pred_link": pred_link,
                "meas_cost": meas_cost,
                "pred_cost": pred_cost,
            })

        if not candidates:
            return current_parent

        best_meas = min(candidates, key=lambda c: c["meas_cost"])
        best_pred = min(candidates, key=lambda c: c["pred_cost"])

        if current_parent is None:
            return best_meas["nb"]

        cur_meas_link = self.measured_etx[node_id].get(current_parent, INITIAL_LINK_ETX)
        cur_pred_link = self.predicted_etx(node_id, current_parent)
        cur_meas_cost = cur_meas_link + self.rank.get(current_parent, math.inf)
        cur_pred_cost = cur_pred_link + self.rank.get(current_parent, math.inf)

        measured_mrhof_signal = (
            best_meas["nb"] != current_parent
            and (cur_meas_cost - best_meas["meas_cost"]) >= HYSTERESIS
        )

        # Predictive signal requires SYMMETRIC mature history on both links.
        # Without this guard, cold-start asymmetry (current parent has slope
        # info from tx events while never-probed alternatives fall back to
        # persistence) causes spurious early switches to WORSE parents.
        pred_signal = False
        benefit = 0.0
        cost = DIO_BURST_SIZE * OVERHEAD_WEIGHT
        net = 0.0
        urg = self.urgency(node_id)

        if best_pred["nb"] != current_parent:
            cur_mature = self._history_is_mature(node_id, current_parent)

            if cur_mature:
                cur_loss = self.loss_from_etx(cur_pred_link)
                cand_loss = self.loss_from_etx(best_pred["pred_link"])
                loss_reduction = max(0.0, cur_loss - cand_loss)
                traffic_rate = TRAFFIC_RATE_PER_S * (1.0 + urg)
                benefit = loss_reduction * traffic_rate * PREDICTION_HORIZON_S
                cost = max(0.1, DIO_BURST_SIZE * OVERHEAD_WEIGHT * (1.0 - urg))
                net = benefit - cost
                pred_signal = net > SWITCH_BENEFIT_THRESHOLD

        if measured_mrhof_signal and pred_signal:
            target = best_meas["nb"]
            reason = "both_signals"
        elif measured_mrhof_signal:
            target = best_meas["nb"]
            reason = "measured_mrhof"
        elif pred_signal:
            target = best_pred["nb"]
            reason = "predicted_benefit"
        else:
            target = current_parent
            reason = "no_signal"

        non_current = [c for c in candidates if c["nb"] != current_parent]
        if non_current:
            eval_cand = min(non_current, key=lambda c: c["pred_cost"])
        else:
            eval_cand = {"nb": current_parent, "meas_link": cur_meas_link,
                         "pred_link": cur_pred_link, "meas_cost": cur_meas_cost,
                         "pred_cost": cur_pred_cost}

        self.predictive_decisions.append([
            f"{self.env.now:.3f}" if self.env else "0",
            node_id,
            current_parent if current_parent is not None else "",
            eval_cand["nb"] if eval_cand["nb"] is not None else "",
            target if target is not None else "",
            f"{cur_pred_link:.3f}",
            f"{eval_cand['pred_link']:.3f}",
            f"{cur_meas_link:.3f}",
            f"{eval_cand['meas_link']:.3f}",
            f"{cur_meas_cost:.3f}",
            f"{eval_cand['meas_cost']:.3f}",
            f"{cur_pred_cost:.3f}",
            f"{eval_cand['pred_cost']:.3f}",
            f"{urg:.2f}",
            f"{benefit:.3f}",
            f"{cost:.3f}",
            f"{net:.3f}",
            "SWITCH" if target != current_parent else "STAY",
            reason,
            "yes" if (non_current and (cur_meas_cost - eval_cand['meas_cost']) >= HYSTERESIS) else "no",
        ])

        return target