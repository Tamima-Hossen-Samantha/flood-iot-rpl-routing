"""Shared probing mechanisms: regular + recovery."""

from config import PROBE_INTERVAL_S, PROBE_COST_UNITS, RECOVERY_PROBE_INTERVAL_S


class Prober:
    def __init__(self, nodes, by_id, router, battery, rng_link, effective_etx_fn):
        self.nodes = nodes
        self.by_id = by_id
        self.router = router
        self.battery = battery
        self.rng_link = rng_link
        self.effective_etx = effective_etx_fn
        self.env = None
        self.regular_probes_sent = 0
        self.regular_probes_succeeded = 0
        self.recovery_probes_sent = 0
        self.recovery_probes_succeeded = 0

    def bind_env(self, env):
        self.env = env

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
                target = self.rng_link.choice(candidates)
                target_node = self.by_id[target]
                etx_true = self.effective_etx(n, target_node)
                succeeded, attempts = self.router.simulate_attempts(etx_true)
                self.router.update_measured_etx(n.node_id, target, attempts, succeeded)
                self.battery.drain(n.node_id, attempts * PROBE_COST_UNITS, "probe")
                self.router.record_tx_outcome(n.node_id, target, succeeded)
                self.regular_probes_sent += 1
                if succeeded:
                    self.regular_probes_succeeded += 1
    def recovery_process(self):
        while True:
            yield self.env.timeout(RECOVERY_PROBE_INTERVAL_S)
            for n in self.nodes:
                if n.is_gateway or n.node_id in self.battery.dead_sensors:
                    continue
                if not self.router.unreachable[n.node_id]:
                    continue
                target = self.rng_link.choice(list(self.router.unreachable[n.node_id]))
                target_node = self.by_id[target]
                etx_true = self.effective_etx(n, target_node)
                succeeded, attempts = self.router.simulate_attempts(etx_true)
                self.router.update_measured_etx(n.node_id, target, attempts, succeeded)
                self.battery.drain(n.node_id, attempts * PROBE_COST_UNITS, "recovery probe")
                self.router.record_tx_outcome(n.node_id, target, succeeded)
                self.recovery_probes_sent += 1
                if succeeded:
                    self.recovery_probes_succeeded += 1