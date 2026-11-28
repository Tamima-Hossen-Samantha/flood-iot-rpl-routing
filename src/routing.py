"""Dynamic MRHOF: measured ETX, parent choice, hysteresis, loop check."""

import math
import random
from config import (
    MAX_ATTEMPTS, ETX_EWMA_ALPHA, INITIAL_LINK_ETX,
    HYSTERESIS, DIO_BURST_SIZE, DIO_COST,
    UNREACHABLE_THRESHOLD, MRHOF_CHECK_INTERVAL_S,
)
from dodag import link_etx


class Router:
    # MRHOF switch threshold (path-cost units). Subclasses may override; the
    # predictive router keeps using config.HYSTERESIS directly (unchanged).
    hysteresis = HYSTERESIS

    def __init__(self, nodes, by_id, initial_dodag, rng_link, battery,
                 link_sampler=None):
        self.nodes = nodes
        self.by_id = by_id
        self.rng_link = rng_link
        self.link_sampler = link_sampler  # crn.LinkSampler or None
        self.battery = battery
        self.env = None  # set by sim

        # Noisy initial measured ETX
        self.measured_etx: dict[int, dict[int, float]] = {}
        self.etx_last_update: dict[int, dict[int, float]] = {}
        for n in nodes:
            self.measured_etx[n.node_id] = {}
            self.etx_last_update[n.node_id] = {}
            for nb_id in n.neighbors:
                nb = by_id[nb_id]
                true_etx = link_etx(n, nb)
                noise = 1.0 + (rng_link.random() - 0.5) * 0.6
                self.measured_etx[n.node_id][nb_id] = max(1.0, true_etx * noise)
                self.etx_last_update[n.node_id][nb_id] = 0.0

        # Parent + rank (shared references with Simulator)
        self.parent: dict[int, int | None] = {
            nid: info["parent"] for nid, info in initial_dodag.items()
        }
        self.rank: dict[int, float] = {
            nid: info["rank"] for nid, info in initial_dodag.items()
        }
        self.initial_parent: dict[int, int | None] = dict(self.parent)

        # Local unreachability (per node's view)
        self.unreachable: dict[int, set[int]] = {n.node_id: set() for n in nodes}
        self.consec_failures: dict[int, dict[int, int]] = {
            n.node_id: {nb_id: 0 for nb_id in n.neighbors} for n in nodes
        }

        # Switch counters + log
        self.switches_per_sensor: dict[int, int] = {
            n.node_id: 0 for n in nodes if not n.is_gateway
        }
        self.total_switches = 0
        self.dio_sent = 0
        self.switch_events: list[list] = []
        self.loop_warnings: list[str] = []

    # Called by sim after MQTT setup
    def bind_env(self, env):
        self.env = env

    def simulate_attempts(self, etx_true: float, key=None) -> tuple[bool, int]:
        """Up to MAX_ATTEMPTS tries, each succeeding with prob 1/etx_true.

        With a link_sampler and a key, the draws are common random numbers
        (identical across methods for the same key). Without them, falls back
        to the shared rng_link stream (used by the standalone mechanism tests).
        """
        if self.link_sampler is not None and key is not None:
            return self.link_sampler.attempts(etx_true, MAX_ATTEMPTS, *key)
        if etx_true < 1:
            etx_true = 1.0
        for attempt in range(1, MAX_ATTEMPTS + 1):
            if self.rng_link.random() < 1.0 / etx_true:
                return True, attempt
        return False, MAX_ATTEMPTS

    def update_measured_etx(self, node_id, neighbor_id, attempts, succeeded):
        observation = float(attempts) if succeeded else float(MAX_ATTEMPTS) * 1.5
        old = self.measured_etx[node_id].get(neighbor_id, INITIAL_LINK_ETX)
        new = ETX_EWMA_ALPHA * observation + (1 - ETX_EWMA_ALPHA) * old
        self.measured_etx[node_id][neighbor_id] = new
        if self.env is not None:
            self.etx_last_update[node_id][neighbor_id] = self.env.now

    def record_tx_outcome(self, node_id, neighbor_id, succeeded):
        if succeeded:
            self.consec_failures[node_id][neighbor_id] = 0
            self.unreachable[node_id].discard(neighbor_id)
        else:
            self.consec_failures[node_id][neighbor_id] += 1
            if self.consec_failures[node_id][neighbor_id] >= UNREACHABLE_THRESHOLD:
                self.unreachable[node_id].add(neighbor_id)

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
            link_cost = self.measured_etx[node_id].get(nb_id, INITIAL_LINK_ETX)
            candidates.append((link_cost + nb_rank, nb_id))

        if not candidates:
            return current_parent

        candidates.sort()
        best_cost, best_id = candidates[0]
        if current_parent is None:
            return best_id

        current_cost = (self.measured_etx[node_id].get(current_parent, INITIAL_LINK_ETX)
                        + self.rank.get(current_parent, math.inf))
        if best_id == current_parent:
            return current_parent
        if current_cost - best_cost >= self.hysteresis:
            return best_id
        return current_parent

    def log_switch(self, nid, old_parent, new_parent, old_cost, new_cost, reason):
        old_link = (self.measured_etx[nid].get(old_parent, float("nan"))
                    if old_parent is not None else float("nan"))
        new_link = (self.measured_etx[nid].get(new_parent, float("nan"))
                    if new_parent is not None else float("nan"))
        old_rank = self.rank.get(old_parent, float("nan")) if old_parent is not None else float("nan")
        new_rank = self.rank.get(new_parent, float("nan")) if new_parent is not None else float("nan")
        self.switch_events.append([
            f"{self.env.now:.3f}", nid,
            old_parent if old_parent is not None else "",
            new_parent if new_parent is not None else "",
            f"{old_link:.3f}" if not math.isnan(old_link) else "",
            f"{old_rank:.3f}" if not math.isnan(old_rank) else "",
            f"{new_link:.3f}" if not math.isnan(new_link) else "",
            f"{new_rank:.3f}" if not math.isnan(new_rank) else "",
            f"{old_cost:.3f}" if math.isfinite(old_cost) else "inf",
            f"{new_cost:.3f}" if math.isfinite(new_cost) else "inf",
            f"{old_cost - new_cost:.3f}" if math.isfinite(old_cost) and math.isfinite(new_cost) else "inf",
            reason,
        ])

    def verify_loop_free(self) -> list[int]:
        bad = []
        for nid in self.by_id:
            if self.by_id[nid].is_gateway:
                continue
            seen = set()
            cur = nid
            reached = False
            for _ in range(100):
                if cur is None or cur in seen:
                    break
                seen.add(cur)
                if self.by_id[cur].is_gateway:
                    reached = True
                    break
                cur = self.parent.get(cur)
            if not reached:
                bad.append(nid)
        return bad

    def mrhof_process(self):
        while True:
            yield self.env.timeout(MRHOF_CHECK_INTERVAL_S)
            ordered = sorted(
                [n.node_id for n in self.nodes],
                key=lambda nid: self.rank.get(nid, math.inf),
            )
            for nid in ordered:
                if self.by_id[nid].is_gateway:
                    continue
                if nid in self.battery.dead_sensors:
                    continue
                new_parent = self.choose_parent(nid)
                old_parent = self.parent.get(nid)

                if new_parent != old_parent:
                    old_cost = (self.measured_etx[nid].get(old_parent, INITIAL_LINK_ETX)
                                + self.rank.get(old_parent, math.inf)
                                ) if old_parent is not None else math.inf
                    new_cost = (self.measured_etx[nid].get(new_parent, INITIAL_LINK_ETX)
                                + self.rank.get(new_parent, math.inf)
                                ) if new_parent is not None else math.inf
                    reason = ("hysteresis_pass"
                              if math.isfinite(old_cost) and (old_cost - new_cost) >= self.hysteresis
                              else "initial_or_forced")
                    self.log_switch(nid, old_parent, new_parent, old_cost, new_cost, reason)
                    self.parent[nid] = new_parent
                    self.switches_per_sensor[nid] += 1
                    self.total_switches += 1
                    self.dio_sent += DIO_BURST_SIZE
                    self.battery.drain(nid, DIO_BURST_SIZE * DIO_COST, "DIO burst")

                if new_parent is not None:
                    link = self.measured_etx[nid].get(new_parent, INITIAL_LINK_ETX)
                    self.rank[nid] = link + self.rank.get(new_parent, math.inf)

            bad = self.verify_loop_free()
            if bad:
                msg = f"[t={self.env.now:.1f}s] loops/broken chains at nodes {bad}"
                print(f"WARNING: {msg}")
                self.loop_warnings.append(msg)