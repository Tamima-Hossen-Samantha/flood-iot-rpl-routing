"""Shared probing mechanisms: regular + recovery.

Randomness is per node (target choice) and per probe (outcome), so a
different routing decision at one node cannot shift the probe outcomes of
every other node. See crn.py for why.
"""

from config import PROBE_INTERVAL_S, PROBE_COST_UNITS, RECOVERY_PROBE_INTERVAL_S
from crn import keyed_rng


class Prober:
    def __init__(self, nodes, by_id, router, battery, rng_link, effective_etx_fn,
                 seed=None):
        self.nodes = nodes
        self.by_id = by_id
        self.router = router
        self.battery = battery
        self.rng_link = rng_link          # fallback when seed is None
        self.effective_etx = effective_etx_fn
        self.seed = seed
        self.env = None
        self._choice_rng = {}
        if seed is not None:
            for n in nodes:
                self._choice_rng[n.node_id] = keyed_rng(seed, "probe-choice", n.node_id)
        self.regular_probes_sent = 0
        self.regular_probes_succeeded = 0
        self.recovery_probes_sent = 0
        self.recovery_probes_succeeded = 0

    def bind_env(self, env):
        self.env = env

    def _rng_for(self, node_id):
        return self._choice_rng.get(node_id, self.rng_link)

    def _probe(self, n, target, kind, reason):
        target_node = self.by_id[target]
        etx_true = self.effective_etx(n, target_node)
        key = (kind, n.node_id, target, f"{self.env.now:.3f}")
        succeeded, attempts = self.router.simulate_attempts(etx_true, key=key)
        self.router.update_measured_etx(n.node_id, target, attempts, succeeded)
        self.battery.drain(n.node_id, attempts * PROBE_COST_UNITS, reason)
        self.router.record_tx_outcome(n.node_id, target, succeeded)
        return succeeded

    def regular_process(self):
        while True:
            yield self.env.timeout(PROBE_INTERVAL_S)
            for n in self.nodes:
                if n.is_gateway or n.node_id in self.battery.dead_sensors:
                    continue
                current_parent = self.router.parent.get(n.node_id)
                candidates = [nb for nb in n.neighbors
                              if nb != current_parent
                              and nb not in self.router.unreachable[n.node_id]]
                if not candidates:
                    continue
                target = self._rng_for(n.node_id).choice(candidates)
                ok = self._probe(n, target, "probe", "probe")
                self.regular_probes_sent += 1
                if ok:
                    self.regular_probes_succeeded += 1

    def recovery_process(self):
        while True:
            yield self.env.timeout(RECOVERY_PROBE_INTERVAL_S)
            for n in self.nodes:
                if n.is_gateway or n.node_id in self.battery.dead_sensors:
                    continue
                if not self.router.unreachable[n.node_id]:
                    continue
                pool = sorted(self.router.unreachable[n.node_id])
                target = self._rng_for(n.node_id).choice(pool)
                ok = self._probe(n, target, "recovery", "recovery probe")
                self.recovery_probes_sent += 1
                if ok:
                    self.recovery_probes_succeeded += 1
