"""Simulator orchestrator.

    result = run(seed=42, scenario=scenarios.preset("single-link"), method="predictive")

run() takes every input as an argument and returns a RunResult. It does not
read or write module-level state, so experiments and the dashboard can call
it repeatedly in one process without importlib.reload tricks. Writing CSVs
and publishing to MQTT are optional side effects controlled by arguments.

CLI:
    python src/sim.py [method] [scenario] [--seed N] [--mqtt] [--save]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import random
from dataclasses import dataclass, field

import simpy
import simpy.rt

from config import (SEED, SIM_DURATION_S, DRAIN_TIME_S, INITIAL_BATTERY,
                    ROUTINE_INTERVAL_S)
from network import make_network
from dodag import build_dodag
from battery import BatteryManager
from routing import Router
from routing_predictive import PredictiveRouter
from routing_baselines import ReactiveRouter, TrendRouter, TunedMRHOF
from routing_reliability import ReliabilityRouter
from probing import Prober
from traffic import TrafficManager
from crn import LinkSampler
from logging_utils import (MessageLogger, save_switches, save_decisions,
                           DATA_DIR, MESSAGE_HEADER)
import scenarios as scn

# Method registry.
#   mrhof        B1 baseline (MRHOF, default hysteresis 1.5)
#   mrhof_tuned  B2 tuned MRHOF (hysteresis 0.5, chosen on dev seeds by tune_mrhof.py)
#   predictive   the proposed method (unchanged since v1)
#   reactive     B3 reactive loss-threshold rule
#   trend        B4 ETX-trend trigger (RL-Probe style, no RSSI)
#   reliability  EXPLORATORY: max delivery-probability metric (not a contribution)
METHODS: dict[str, type] = {
    "mrhof": Router,
    "mrhof_tuned": TunedMRHOF,
    "predictive": PredictiveRouter,
    "reactive": ReactiveRouter,
    "trend": TrendRouter,
    "reliability": ReliabilityRouter,
}
PRIMARY_METHODS = ("mrhof", "predictive")
EXPLORATORY_METHODS = ("reliability",)


@dataclass
class RunResult:
    seed: int
    method: str
    scenario: scn.ScenarioConfig
    stats: dict
    messages: list            # rows matching logging_utils.MESSAGE_HEADER
    switch_events: list
    predictive_decisions: list
    total_switches: int
    dio_sent: int
    switches_per_sensor: dict
    node_coords: list         # (node_id, x, y, is_gateway, is_far)
    neighbors: dict           # node_id -> list[int]
    initial_parent: dict
    final_parent: dict
    dead_sensors: list        # battery + scenario failures
    battery: dict
    probes: dict
    loop_warnings: list
    broken_chains: list
    routine_interval_s: float = ROUTINE_INTERVAL_S
    energy_used: float = 0.0       # sum of modelled tx/probe/DIO cost units, all sensors
    topology_hash: str = ""
    files: dict = field(default_factory=dict)

    @property
    def offered_alarm_miss_rate(self) -> float:
        """(late + lost + suppressed) / (generated + suppressed). Counts alarms a
        dead sensor could not send as misses, so losing sensors is not rewarded."""
        s = self.stats
        n = s["alarms_generated"] + s["alarms_suppressed"]
        return (s["alarms_late"] + s["alarms_lost"] + s["alarms_suppressed"]) / n if n else 0.0

    @property
    def operational_sensors(self) -> int:
        return self.battery["total"] - len(self.dead_sensors)

    @property
    def alarm_miss_rate(self) -> float:
        s = self.stats
        n = s["alarms_generated"]
        return (s["alarms_late"] + s["alarms_lost"]) / n if n else 0.0

    @property
    def routine_delivery_rate(self) -> float:
        s = self.stats
        n = s["routine_generated"]
        return s["routine_delivered"] / n if n else 0.0

    def alarm_outcomes(self) -> dict:
        """{(sensor_id, generated_at_s): status} for every alarm. Keys are
        identical across methods on the same seed+scenario (CRN)."""
        out = {}
        for row in self.messages:
            if row[2] == "alarm":
                out[(int(row[1]), row[3])] = row[7]
        return out


def build_router(method: str, nodes, by_id, initial_dodag, rng_init, sampler):
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; expected one of {list(METHODS)}")
    return METHODS[method](nodes, by_id, initial_dodag, rng_init, None,
                           link_sampler=sampler)


def run(seed: int = SEED,
        scenario: scn.ScenarioConfig | None = None,
        method: str = "mrhof",
        on_deliver=None,
        save_dir: str | None = None,
        realtime_factor: float | None = None,
        verbose: bool = False,
        routine_interval_s: float = ROUTINE_INTERVAL_S,
        alarm_rate_scale: float = 1.0,
        alarm_deadline_s: float | None = None) -> RunResult:
    """Run one simulation.

    seed            topology + all randomness
    scenario        ScenarioConfig (default: stable preset)
    method          key in METHODS
    on_deliver      callback(msg, status, latency_s) at the gateway (e.g. MQTT)
    save_dir        if given, write messages/switches/decisions CSVs there
    realtime_factor if given, 1 sim second = factor wall seconds (dashboard
                    live feed). None = run as fast as possible.
    routine_interval_s  seconds between routine readings per sensor
                    (60 = primary operating point, 5 = high-load comparison)
    """
    if scenario is None:
        scenario = scn.preset("stable")

    if realtime_factor:
        env = simpy.rt.RealtimeEnvironment(factor=realtime_factor, strict=False)
    else:
        env = simpy.Environment()

    nodes = make_network(n_random=25, n_far=5, seed=seed)
    initial_dodag = build_dodag(nodes)
    by_id = {n.node_id: n for n in nodes}
    for ev in scn.events(scenario):
        if ev.action != "none" and (ev.target not in by_id or by_id[ev.target].is_gateway):
            raise ValueError(f"scenario target {ev.target} is not a sensor id")
    queues = {n.node_id: simpy.Store(env) for n in nodes}

    # Initial measured-ETX noise: same draws for every method on this seed.
    rng_init = random.Random(seed + 1)
    sampler = LinkSampler(seed)

    router = build_router(method, nodes, by_id, initial_dodag, rng_init, sampler)
    battery = BatteryManager(nodes, by_id, router.parent, router.rank)
    router.battery = battery

    effective_etx = scn.make_effective_etx(env, scenario, router.initial_parent)
    prober = Prober(nodes, by_id, router, battery, rng_init, effective_etx, seed=seed)

    logger = MessageLogger()
    traffic = TrafficManager(nodes, by_id, router, battery, queues, seed, scenario,
                             effective_etx, logger.make_log_fn(env), on_deliver,
                             routine_interval_s=routine_interval_s,
                             alarm_rate_scale=alarm_rate_scale,
                             **({"alarm_deadline_s": alarm_deadline_s}
                                if alarm_deadline_s is not None else {}))
    if hasattr(router, "set_traffic"):
        router.set_traffic(traffic)

    router.bind_env(env)
    prober.bind_env(env)
    traffic.bind_env(env)
    battery.env = env

    for n in nodes:
        env.process(traffic.forwarder(n.node_id))
        if not n.is_gateway:
            env.process(traffic.sensor_generator(n.node_id))
    env.process(router.mrhof_process())
    env.process(prober.regular_process())
    env.process(prober.recovery_process())

    env.run(until=SIM_DURATION_S + DRAIN_TIME_S)
    traffic.drain_leftover_queues()

    dead = set(battery.dead_sensors)
    for ev in scn.events(scenario):
        if scn.is_dead(scenario, ev.target, env.now):
            dead.add(ev.target)

    result = RunResult(
        seed=seed, method=method, scenario=scenario,
        stats=dict(traffic.stats),
        messages=logger.events,
        switch_events=router.switch_events,
        predictive_decisions=getattr(router, "predictive_decisions", []),
        total_switches=router.total_switches,
        dio_sent=router.dio_sent,
        switches_per_sensor=dict(router.switches_per_sensor),
        node_coords=[(n.node_id, n.x, n.y, n.is_gateway, n.is_far) for n in nodes],
        neighbors={n.node_id: list(n.neighbors) for n in nodes},
        initial_parent=dict(router.initial_parent),
        final_parent=dict(router.parent),
        dead_sensors=sorted(dead),
        battery=battery.summary(),
        probes={
            "regular_sent": prober.regular_probes_sent,
            "regular_ok": prober.regular_probes_succeeded,
            "recovery_sent": prober.recovery_probes_sent,
            "recovery_ok": prober.recovery_probes_succeeded,
        },
        loop_warnings=list(router.loop_warnings),
        broken_chains=router.verify_loop_free(),
        routine_interval_s=float(routine_interval_s),
        energy_used=sum(INITIAL_BATTERY - b for nid, b in battery.battery.items()
                        if not by_id[nid].is_gateway),
        topology_hash=topology_hash(nodes),
    )

    if save_dir:
        result.files = save_result(result, save_dir)
    if verbose:
        print_report(result)
    return result


def topology_hash(nodes) -> str:
    """Short fingerprint of the accepted layout, for the experiment manifest."""
    key = ";".join(f"{n.node_id}:{n.x:.3f},{n.y:.3f}" for n in nodes)
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def save_result(result: RunResult, out_dir: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    tag = f"{result.scenario.name}_{result.method}_seed{result.seed}"
    paths = {
        "messages": os.path.join(out_dir, f"{tag}_messages.csv"),
        "switches": os.path.join(out_dir, f"{tag}_switches.csv"),
    }
    with open(paths["messages"], "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(MESSAGE_HEADER)
        w.writerows(result.messages)
    save_switches(paths["switches"], result.switch_events)
    if result.predictive_decisions:
        paths["decisions"] = os.path.join(out_dir, f"{tag}_predictive_decisions.csv")
        save_decisions(paths["decisions"], result.predictive_decisions)
    return paths


def print_report(r: RunResult) -> None:
    s = r.stats
    print("=" * 72)
    print(f"Method: {r.method}   Seed: {r.seed}   Routine interval: {r.routine_interval_s:g} s"
          f"   Topology: {r.topology_hash}")
    print(f"Scenario: {scn.describe(r.scenario)}")
    print()
    print("ROUTINE")
    print(f"  Generated: {s['routine_generated']}, Delivered: {s['routine_delivered']} "
          f"({100 * r.routine_delivery_rate:.1f}%), Dropped: {s['routine_dropped']}")
    print("ALARMS")
    print(f"  Generated: {s['alarms_generated']}, On time: {s['alarms_on_time']}, "
          f"Late: {s['alarms_late']}, Lost: {s['alarms_lost']}")
    print(f"  Deadline-miss ratio: {100 * r.alarm_miss_rate:.1f}%")
    print(f"  Suppressed (sensor dead): {s['alarms_suppressed']} alarms, "
          f"{s['routine_suppressed']} routine readings")
    print(f"  Offered-alarm miss ratio (suppressed count as missed): "
          f"{100 * r.offered_alarm_miss_rate:.1f}%")
    print("ROUTING")
    active = sum(1 for c in r.switches_per_sensor.values() if c > 0)
    print(f"  Parent switches: {r.total_switches} "
          f"(across {active}/{len(r.switches_per_sensor)} sensors)")
    print(f"  Modeled DIO overhead: {r.dio_sent}")
    print(f"  Energy used (all sensors, cost units): {r.energy_used:.0f}")
    if r.loop_warnings:
        print(f"  Mid-run loop warnings: {len(r.loop_warnings)}")
    p = r.probes
    print("PROBING")
    print(f"  Regular probes:  {p['regular_sent']} sent, {p['regular_ok']} ok")
    print(f"  Recovery probes: {p['recovery_sent']} sent, {p['recovery_ok']} ok")
    b = r.battery
    print("SENSORS")
    print(f"  Failed sensors: {r.dead_sensors or 'none'}")
    print(f"  Operational: {b['total'] - len(r.dead_sensors)}/{b['total']}")
    print(f"  Battery remaining: min={b['min']:.0f}, avg={b['avg']:.0f}, "
          f"max={b['max']:.0f} (start {INITIAL_BATTERY})")
    if r.broken_chains:
        print(f"WARNING: broken chains at nodes {r.broken_chains}")
    else:
        print("Loop-free check: all parent chains terminate at the gateway.")
    for k, v in r.files.items():
        print(f"{k}: {v}")


def make_mqtt_publisher(method: str, run_id: str, broker: str, port: int):
    """Return (on_deliver, close) publishing to flood/<run_id>/<method>/sensor<id>/<type>.
    Returns (None, noop) if the broker is unreachable."""
    import json
    import paho.mqtt.client as mqtt
    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        client.connect(broker, port, keepalive=60)
        client.loop_start()
    except Exception as e:
        print(f"WARNING: MQTT disabled ({e})")
        return None, lambda: None

    def on_deliver(msg, status, latency_s):
        topic = f"flood/{run_id}/{method}/sensor{msg['source']}/{msg['type']}"
        payload = json.dumps({
            "run_id": run_id,
            "method": method,
            "sensor_id": msg["source"],
            "type": msg["type"],
            "water_level": msg["water"],
            "latency_ms": round(latency_s * 1000, 1),
            "status": status,
            "hops": len(msg["path"]) - 1,
            "path": msg["path"],
            "sim_time_s": round(msg["generated"] + latency_s, 2),
        })
        try:
            client.publish(topic, payload, qos=1)
        except Exception:
            pass

    def close():
        client.loop_stop()
        client.disconnect()

    return on_deliver, close


def main():
    from config import BROKER, PORT
    ap = argparse.ArgumentParser(description="Run one flood-IoT RPL simulation.")
    ap.add_argument("method", nargs="?", default="mrhof", choices=list(METHODS))
    ap.add_argument("scenario", nargs="?", default="single-link", choices=scn.PRESETS)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--target", type=int, default=17)
    ap.add_argument("--routine", type=float, default=ROUTINE_INTERVAL_S,
                    help="seconds between routine readings (default 60)")
    ap.add_argument("--mqtt", action="store_true", help="publish deliveries to the broker")
    ap.add_argument("--save", action="store_true", help=f"write CSVs to {DATA_DIR}")
    args = ap.parse_args()

    on_deliver, close = (None, lambda: None)
    if args.mqtt:
        on_deliver, close = make_mqtt_publisher(args.method, f"cli-seed{args.seed}",
                                                BROKER, PORT)
    try:
        run(seed=args.seed, scenario=scn.preset(args.scenario, target=args.target),
            method=args.method, on_deliver=on_deliver,
            save_dir=DATA_DIR if args.save else None, verbose=True,
            routine_interval_s=args.routine)
    finally:
        close()


if __name__ == "__main__":
    main()
