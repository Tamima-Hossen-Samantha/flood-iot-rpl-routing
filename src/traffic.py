"""Traffic generation (routine + alarms) and forwarder.

Flood modeling: on scenarios where sensor DEGRADE_TARGET suffers link
degradation, that same sensor experiences a rising-water event — the two
are joint effects of a single storm. Water ramps from a dry baseline up to
flood level, which drives sensor_state through NORMAL -> WARNING -> DANGER
and elevates alarm probability. Both methods see identical water and alarm
schedules on the same seed.
"""

from config import (
    SIM_DURATION_S, ROUTINE_INTERVAL_S, ALARM_PROB_PER_S, ALARM_DEADLINE_S,
    TX_TIME_MS, BACKOFF_MS, TX_COST,
)
import scenarios
import sensor_state as ss

# Flood event parameters (applied to DEGRADE_TARGET in single-link/all-links)
FLOOD_LEAD_TIME_S = 40.0        # water rise starts this many seconds before
                                 # link degradation begins
FLOOD_RAMP_DURATION_S = 100.0   # time to go from baseline to peak water
FLOOD_BASELINE_WATER_M = 1.0    # dry baseline
FLOOD_PEAK_WATER_M = 3.5        # flood peak
FLOOD_WATER_NOISE_M = 0.25      # +/- noise on routine readings in the event
FLOOD_ALARM_PROB_MULT = 4.0     # alarm prob multiplier for the flooded node
                                 # during the event


class TrafficManager:
    def __init__(self, nodes, by_id, router, battery, queues, rng_traffic, rng_data,
                 effective_etx_fn, log_fn, mqtt_publish_fn):
        self.nodes = nodes
        self.by_id = by_id
        self.router = router
        self.battery = battery
        self.queues = queues
        self.rng_traffic = rng_traffic
        self.rng_data = rng_data
        self.effective_etx = effective_etx_fn
        self.log = log_fn
        self.mqtt_publish = mqtt_publish_fn
        self.env = None
        self.generation_stop_time = SIM_DURATION_S

        self.stats = {
            "routine_generated": 0, "routine_delivered": 0, "routine_dropped": 0,
            "alarms_generated": 0, "alarms_on_time": 0, "alarms_late": 0,
            "alarms_lost": 0,
        }

    def bind_env(self, env):
        self.env = env

    # ----- Flood event modeling -----

    def _in_flood_event(self, node_id: int, now: float) -> bool:
        """True if this node is inside the modeled storm/flood event right now."""
        if scenarios.SCENARIO not in ("single-link", "all-links"):
            return False
        if node_id != scenarios.DEGRADE_TARGET:
            return False
        flood_start = scenarios.DEGRADE_START_S - FLOOD_LEAD_TIME_S
        flood_end = scenarios.DEGRADE_END_S
        return flood_start <= now < flood_end

    def _flood_water_level(self, now: float) -> float:
        """Rising water level at a flooded node (pre-noise). Linear ramp from
        baseline to peak over FLOOD_RAMP_DURATION_S, then holds at peak until
        the flood event ends."""
        flood_start = scenarios.DEGRADE_START_S - FLOOD_LEAD_TIME_S
        ramp_end = flood_start + FLOOD_RAMP_DURATION_S
        if now >= ramp_end:
            return FLOOD_PEAK_WATER_M
        frac = (now - flood_start) / FLOOD_RAMP_DURATION_S
        frac = max(0.0, min(1.0, frac))
        return FLOOD_BASELINE_WATER_M + frac * (FLOOD_PEAK_WATER_M - FLOOD_BASELINE_WATER_M)

    def _routine_water(self, node_id: int) -> float:
        """Water reading for a routine message."""
        now = self.env.now
        if self._in_flood_event(node_id, now):
            base = self._flood_water_level(now)
            noise = self.rng_data.uniform(-FLOOD_WATER_NOISE_M, FLOOD_WATER_NOISE_M)
            return round(max(0.5, base + noise), 2)
        return round(self.rng_data.uniform(0.5, 2.0), 2)

    def _alarm_water(self, node_id: int) -> float:
        """Water reading attached to an alarm. During a flood this reflects
        the actual rising water; otherwise use the default alarm range."""
        now = self.env.now
        if self._in_flood_event(node_id, now):
            base = self._flood_water_level(now)
            noise = self.rng_data.uniform(-FLOOD_WATER_NOISE_M, FLOOD_WATER_NOISE_M)
            # An alarm firing means water observed high -> floor at WARNING.
            return round(max(ss.WARNING_LEVEL_M, base + noise), 2)
        return round(self.rng_data.uniform(2.5, 4.0), 2)

    def _alarm_prob(self, node_id: int) -> float:
        """Per-second alarm probability. Elevated at the flooded node during
        the event to match the elevated hazard."""
        if self._in_flood_event(node_id, self.env.now):
            return min(1.0, ALARM_PROB_PER_S * FLOOD_ALARM_PROB_MULT)
        return ALARM_PROB_PER_S

    # ----- Processes -----

    def sensor_generator(self, node_id: int):
        node = self.by_id[node_id]
        if node.is_gateway:
            return
        next_routine = self.env.now
        while True:
            now = self.env.now
            if now >= self.generation_stop_time:
                return

            if scenarios.is_dead_by_scenario(node_id, now):
                yield self.env.timeout(1.0)
                continue
            if node_id in self.battery.dead_sensors:
                yield self.env.timeout(1.0)
                continue

            if now >= next_routine and now < self.generation_stop_time:
                water = self._routine_water(node_id)
                msg = {
                    "id": f"r{node_id}-{self.stats['routine_generated']}",
                    "type": "routine",
                    "source": node_id,
                    "generated": now,
                    "deadline": None,
                    "water": water,
                    "path": [node_id],
                }
                self.stats["routine_generated"] += 1
                if hasattr(self.router, "sensor_state"):
                    self.router.sensor_state[node_id] = ss.classify(water)
                yield self.queues[node_id].put(msg)
                next_routine += ROUTINE_INTERVAL_S

            if (now < self.generation_stop_time
                    and self.rng_traffic.random() < self._alarm_prob(node_id)):
                water = self._alarm_water(node_id)
                msg = {
                    "id": f"a{node_id}-{self.stats['alarms_generated']}",
                    "type": "alarm",
                    "source": node_id,
                    "generated": now,
                    "deadline": now + ALARM_DEADLINE_S,
                    "water": water,
                    "path": [node_id],
                }
                self.stats["alarms_generated"] += 1
                if hasattr(self.router, "sensor_state"):
                    self.router.sensor_state[node_id] = ss.classify(water)
                yield self.queues[node_id].put(msg)

            yield self.env.timeout(1.0)

    def forwarder(self, node_id: int):
        node = self.by_id[node_id]
        while True:
            msg = yield self.queues[node_id].get()
            if node.is_gateway:
                self.deliver(msg)
                continue

            if scenarios.is_dead_by_scenario(node_id, self.env.now):
                self.drop(msg, "scenario: target sensor dead")
                continue
            if node_id in self.battery.dead_sensors:
                self.drop(msg, "sensor battery dead")
                continue

            parent_id = self.router.parent.get(node_id)
            if parent_id is None:
                self.drop(msg, "no parent")
                continue
            parent = self.by_id[parent_id]

            etx_true = self.effective_etx(node, parent)
            succeeded, attempts = self.router.simulate_attempts(etx_true)
            tx_time_ms = attempts * TX_TIME_MS + (attempts - 1) * BACKOFF_MS
            yield self.env.timeout(tx_time_ms / 1000.0)

            self.battery.drain(node_id, attempts * TX_COST, "data tx")
            self.router.update_measured_etx(node_id, parent_id, attempts, succeeded)
            self.router.record_tx_outcome(node_id, parent_id, succeeded)

            if not succeeded:
                self.drop(msg, f"link {node_id}->{parent_id} failed after {attempts}")
                continue

            msg["path"] = msg["path"] + [parent_id]
            yield self.queues[parent_id].put(msg)

    def deliver(self, msg: dict) -> None:
        latency_s = self.env.now - msg["generated"]
        if msg["type"] == "routine":
            self.stats["routine_delivered"] += 1
            status = "delivered"
        else:
            if latency_s <= ALARM_DEADLINE_S:
                self.stats["alarms_on_time"] += 1
                status = "on_time"
            else:
                self.stats["alarms_late"] += 1
                status = "late"
        self.log(msg, status)
        self.mqtt_publish(msg, status, latency_s)

    def drop(self, msg: dict, reason: str) -> None:
        if msg["type"] == "routine":
            self.stats["routine_dropped"] += 1
            status = "dropped"
        else:
            self.stats["alarms_lost"] += 1
            status = "lost"
        self.log(msg, status, reason)

    def drain_leftover_queues(self):
        for q in self.queues.values():
            while q.items:
                msg = q.items.pop(0)
                self.drop(msg, "still in queue at end of simulation")