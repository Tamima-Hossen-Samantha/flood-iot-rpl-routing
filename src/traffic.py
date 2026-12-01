"""Traffic generation (routine + alarms) and forwarder.

Flood modeling: when the scenario has flood=True (the single-link and
all-links presets, and custom weaken actions by default), the target sensor
experiences a rising-water event — a joint effect of the same storm that
degrades its radio links. Water ramps from a dry baseline to flood level,
driving sensor_state NORMAL -> WARNING -> DANGER and raising alarm
probability. Both methods see identical water and alarm schedules on the
same seed.

Randomness: each sensor owns its own traffic and data RNG, and every data
transmission draws from a key (message uid, hop, attempt) via crn.py. This
keeps the comparison between methods paired.
"""

from config import (
    SIM_DURATION_S, ROUTINE_INTERVAL_S, ALARM_PROB_PER_S, ALARM_DEADLINE_S,
    TX_TIME_MS, BACKOFF_MS, TX_COST,
)
import scenarios as scn
import sensor_state as ss
from crn import keyed_rng

# Flood event parameters (documented design choices — do not tune)
FLOOD_LEAD_TIME_S = 40.0        # water rise starts this many seconds before
                                 # link degradation begins
FLOOD_RAMP_DURATION_S = 100.0   # time to go from baseline to peak water
FLOOD_BASELINE_WATER_M = 1.0    # dry baseline
FLOOD_PEAK_WATER_M = 3.5        # flood peak
FLOOD_WATER_NOISE_M = 0.25      # +/- noise on readings during the event
FLOOD_ALARM_PROB_MULT = 4.0     # alarm prob multiplier for the flooded node


def message_uid(msg: dict) -> str:
    """Identity of a message that is the same in every method's run."""
    return f"{msg['source']}-{msg['type']}-{msg['generated']:.3f}"


class TrafficManager:
    def __init__(self, nodes, by_id, router, battery, queues, seed: int,
                 scenario: scn.ScenarioConfig, effective_etx_fn, log_fn,
                 on_deliver=None, routine_interval_s: float = ROUTINE_INTERVAL_S,
                 alarm_rate_scale: float = 1.0, alarm_deadline_s: float = ALARM_DEADLINE_S):
        self.nodes = nodes
        self.by_id = by_id
        self.router = router
        self.battery = battery
        self.queues = queues
        self.seed = seed
        self.scenario = scenario
        self.effective_etx = effective_etx_fn
        self.log = log_fn
        self.on_deliver = on_deliver or (lambda msg, status, latency_s: None)
        self.env = None
        self.generation_stop_time = SIM_DURATION_S
        self.routine_interval_s = float(routine_interval_s)
        self.alarm_prob = ALARM_PROB_PER_S * float(alarm_rate_scale)
        self.alarm_deadline_s = float(alarm_deadline_s)

        self.rng_traffic = {n.node_id: keyed_rng(seed, "traffic", n.node_id) for n in nodes}
        self.rng_data = {n.node_id: keyed_rng(seed, "water", n.node_id) for n in nodes}
        # {target: (start, end)}; first event per target wins.
        self._floods = {}
        for target, start, end in scn.flood_windows(scenario, FLOOD_LEAD_TIME_S):
            self._floods.setdefault(target, (start, end))

        self.stats = {
            "routine_generated": 0, "routine_delivered": 0, "routine_dropped": 0,
            "alarms_generated": 0, "alarms_on_time": 0, "alarms_late": 0,
            "alarms_lost": 0,
            # Offered traffic a dead sensor could not send (battery or scenario).
            # The schedule is common to all methods, so these are comparable.
            "routine_suppressed": 0, "alarms_suppressed": 0,
        }

    def bind_env(self, env):
        self.env = env

    # ----- Flood event modeling -----

    def _in_flood_event(self, node_id: int, now: float) -> bool:
        w = self._floods.get(node_id)
        if w is None:
            return False
        start, end = w
        return start <= now < end

    def _flood_water_level(self, node_id: int, now: float) -> float:
        """Linear ramp from baseline to peak over FLOOD_RAMP_DURATION_S, then
        hold at peak until the flood event ends."""
        flood_start = self._floods[node_id][0]
        frac = (now - flood_start) / FLOOD_RAMP_DURATION_S
        frac = max(0.0, min(1.0, frac))
        return FLOOD_BASELINE_WATER_M + frac * (FLOOD_PEAK_WATER_M - FLOOD_BASELINE_WATER_M)

    def _routine_water(self, node_id: int) -> float:
        now = self.env.now
        rng = self.rng_data[node_id]
        if self._in_flood_event(node_id, now):
            base = self._flood_water_level(node_id, now)
            noise = rng.uniform(-FLOOD_WATER_NOISE_M, FLOOD_WATER_NOISE_M)
            return round(max(0.5, base + noise), 2)
        return round(rng.uniform(0.5, 2.0), 2)

    def _alarm_water(self, node_id: int) -> float:
        now = self.env.now
        rng = self.rng_data[node_id]
        if self._in_flood_event(node_id, now):
            base = self._flood_water_level(node_id, now)
            noise = rng.uniform(-FLOOD_WATER_NOISE_M, FLOOD_WATER_NOISE_M)
            # An alarm firing means water observed high -> floor at WARNING.
            return round(max(ss.WARNING_LEVEL_M, base + noise), 2)
        return round(rng.uniform(2.5, 4.0), 2)

    def _alarm_prob(self, node_id: int) -> float:
        if self._in_flood_event(node_id, self.env.now):
            return min(1.0, self.alarm_prob * FLOOD_ALARM_PROB_MULT)
        return self.alarm_prob

    def _set_state(self, node_id: int, water: float) -> None:
        if hasattr(self.router, "sensor_state"):
            self.router.sensor_state[node_id] = ss.classify(water)

    # ----- Processes -----

    def sensor_generator(self, node_id: int):
        node = self.by_id[node_id]
        if node.is_gateway:
            return
        next_routine = self.env.now
        rng = self.rng_traffic[node_id]
        while True:
            now = self.env.now
            if now >= self.generation_stop_time:
                return

            # Draw the alarm coin every second regardless of node health, so
            # the alarm schedule never depends on what happened earlier.
            alarm_coin = rng.random()

            if (scn.is_dead(self.scenario, node_id, now)
                    or node_id in self.battery.dead_sensors):
                if now >= next_routine:
                    self.stats["routine_suppressed"] += 1
                    next_routine += self.routine_interval_s
                if alarm_coin < self._alarm_prob(node_id):
                    # Logged so every scheduled alarm has exactly one outcome
                    # row in every method's run (keeps per-alarm pairing).
                    self.stats["alarms_suppressed"] += 1
                    self.log({"id": f"a{node_id}-{now:.0f}", "type": "alarm",
                              "source": node_id, "generated": now,
                              "deadline": now + self.alarm_deadline_s, "path": [node_id]},
                             "suppressed", "sensor dead")
                yield self.env.timeout(1.0)
                continue

            if now >= next_routine:
                water = self._routine_water(node_id)
                msg = {
                    "id": f"r{node_id}-{now:.0f}",
                    "type": "routine",
                    "source": node_id,
                    "generated": now,
                    "deadline": None,
                    "water": water,
                    "path": [node_id],
                    "hop": 0,
                }
                self.stats["routine_generated"] += 1
                self._set_state(node_id, water)
                yield self.queues[node_id].put(msg)
                next_routine += self.routine_interval_s

            if alarm_coin < self._alarm_prob(node_id):
                water = self._alarm_water(node_id)
                msg = {
                    "id": f"a{node_id}-{now:.0f}",
                    "type": "alarm",
                    "source": node_id,
                    "generated": now,
                    "deadline": now + self.alarm_deadline_s,
                    "water": water,
                    "path": [node_id],
                    "hop": 0,
                }
                self.stats["alarms_generated"] += 1
                self._set_state(node_id, water)
                yield self.queues[node_id].put(msg)

            yield self.env.timeout(1.0)

    def forwarder(self, node_id: int):
        node = self.by_id[node_id]
        while True:
            msg = yield self.queues[node_id].get()
            if node.is_gateway:
                self.deliver(msg)
                continue

            if scn.is_dead(self.scenario, node_id, self.env.now):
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
            key = ("data", message_uid(msg), msg["hop"], node_id, parent_id)
            succeeded, attempts = self.router.simulate_attempts(etx_true, key=key)
            tx_time_ms = attempts * TX_TIME_MS + (attempts - 1) * BACKOFF_MS
            yield self.env.timeout(tx_time_ms / 1000.0)

            self.battery.drain(node_id, attempts * TX_COST, "data tx")
            self.router.update_measured_etx(node_id, parent_id, attempts, succeeded)
            self.router.record_tx_outcome(node_id, parent_id, succeeded)

            if not succeeded:
                self.drop(msg, f"link {node_id}->{parent_id} failed after {attempts}")
                continue

            msg["path"] = msg["path"] + [parent_id]
            msg["hop"] += 1
            if msg["hop"] > 64:
                self.drop(msg, "hop limit (routing loop)")
                continue
            yield self.queues[parent_id].put(msg)

    def deliver(self, msg: dict) -> None:
        latency_s = self.env.now - msg["generated"]
        if msg["type"] == "routine":
            self.stats["routine_delivered"] += 1
            status = "delivered"
        else:
            if latency_s <= self.alarm_deadline_s:
                self.stats["alarms_on_time"] += 1
                status = "on_time"
            else:
                self.stats["alarms_late"] += 1
                status = "late"
        self.log(msg, status)
        self.on_deliver(msg, status, latency_s)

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
