"""Simulator orchestrator: wires modules to the simpy env, runs, reports."""

import json
import os
import random
import simpy
import paho.mqtt.client as mqtt
from routing_predictive import PredictiveRouter

from config import SEED, SIM_DURATION_S, DRAIN_TIME_S, INITIAL_BATTERY, BROKER, PORT
from network import make_network
from dodag import build_dodag
from battery import BatteryManager
from routing import Router
from probing import Prober
from traffic import TrafficManager
from logging_utils import MessageLogger, save_switches, DATA_DIR
import scenarios


def run(publish_to_mqtt: bool = True, method: str = "mrhof"):
    env = simpy.Environment()
    rng_traffic = random.Random(SEED)
    rng_link = random.Random(SEED + 1)
    rng_data = random.Random(SEED + 2)

    nodes = make_network(n_random=25, n_far=5, seed=SEED)
    initial_dodag = build_dodag(nodes)
    by_id = {n.node_id: n for n in nodes}
    queues = {n.node_id: simpy.Store(env) for n in nodes}

    # Build modules
    if method == "predictive":
        router = PredictiveRouter(nodes, by_id, initial_dodag, rng_link, None)
    else:
        router = Router(nodes, by_id, initial_dodag, rng_link, None)
    battery = BatteryManager(nodes, by_id, router.parent, router.rank)
    router.battery = battery

    effective_etx = scenarios.make_effective_etx(env, router.initial_parent)
    prober = Prober(nodes, by_id, router, battery, rng_link, effective_etx)

    # MQTT
    mqtt_client = None
    if publish_to_mqtt:
        try:
            mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
            mqtt_client.connect(BROKER, PORT, keepalive=60)
            mqtt_client.loop_start()
            print(f"Connected to MQTT broker at {BROKER}:{PORT}")
        except Exception as e:
            print(f"WARNING: MQTT disabled ({e})")
            mqtt_client = None

    def mqtt_publish(msg, status, latency_s):
        if mqtt_client is None:
            return
        topic = f"flood/sensor{msg['source']}/{msg['type']}"
        payload = json.dumps({
            "sensor_id": msg["source"],
            "water_level": msg["water"],
            "latency_ms": round(latency_s * 1000, 1),
            "status": status,
            "sim_time_s": round(env.now, 2),
        })
        try:
            mqtt_client.publish(topic, payload, qos=1)
        except Exception:
            pass

    logger = MessageLogger()
    log_fn = logger.make_log_fn(env)
    traffic = TrafficManager(nodes, by_id, router, battery, queues,
                             rng_traffic, rng_data, effective_etx,
                             log_fn, mqtt_publish)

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

    print(f"Running simulation for {SIM_DURATION_S} s + {DRAIN_TIME_S} s drain...")
    env.run(until=SIM_DURATION_S + DRAIN_TIME_S)
    traffic.drain_leftover_queues()

    # Report
    s = traffic.stats
    total_alarms = s["alarms_generated"]
    miss = (s["alarms_late"] + s["alarms_lost"]) / total_alarms if total_alarms else 0
    print("=" * 72)
    print(f"Scenario: {scenarios.describe()}")
    print()
    print("ROUTINE")
    print(f"  Generated: {s['routine_generated']}, "
          f"Delivered: {s['routine_delivered']} "
          f"({100 * s['routine_delivered'] / max(1, s['routine_generated']):.1f}%), "
          f"Dropped: {s['routine_dropped']}")

    print("ALARMS")
    print(f"  Generated: {s['alarms_generated']}, "
          f"On time: {s['alarms_on_time']}, Late: {s['alarms_late']}, "
          f"Lost: {s['alarms_lost']}")
    print(f"  Deadline-miss ratio: {100 * miss:.1f}%")

    print("ROUTING")
    active = [n for n, c in router.switches_per_sensor.items() if c > 0]
    print(f"  Parent switches: {router.total_switches} "
          f"(across {len(active)}/{len(router.switches_per_sensor)} sensors)")
    print(f"  Modeled DIO overhead: {router.dio_sent}")
    if router.loop_warnings:
        print(f"  Mid-run loop warnings: {len(router.loop_warnings)}")

    print("PROBING")
    r_sent = prober.regular_probes_sent
    r_ok = prober.regular_probes_succeeded
    rec_sent = prober.recovery_probes_sent
    rec_ok = prober.recovery_probes_succeeded
    if r_sent:
        print(f"  Regular probes:  {r_sent} sent, "
              f"{100 * r_ok / r_sent:.1f}% success ({r_ok}/{r_sent})")
    else:
        print("  Regular probes:  0")
    if rec_sent:
        print(f"  Recovery probes: {rec_sent} sent, "
              f"{100 * rec_ok / rec_sent:.1f}% success ({rec_ok}/{rec_sent})")
    else:
        print("  Recovery probes: 0 (nothing was marked unreachable)")

    print("LOCAL UNREACHABLE VIEW")
    tot = sum(len(u) for u in router.unreachable.values())
    nodes_with = [nid for nid, u in router.unreachable.items() if u]
    print(f"  Total unreachable pairs: {tot}, Nodes with any: {len(nodes_with)}")

    print("SENSOR STATE")
    b = battery.summary()
    scenario_dead = []
    if scenarios.SCENARIO == "sensor-death" and env.now >= scenarios.DEATH_TIME_S:
        scenario_dead = [scenarios.DEGRADE_TARGET]
    failed_sensors = set(b["dead"]) | set(scenario_dead)
    operational = b["total"] - len(failed_sensors)
    print(f"  Battery-depleted sensors: {len(b['dead'])} "
          f"{b['dead'] if b['dead'] else ''}")
    print(f"  Scenario-failed sensors: {len(scenario_dead)} "
          f"{scenario_dead if scenario_dead else ''}")
    print(f"  Operational sensors: {operational}/{b['total']}")
    print(f"  Battery remaining (modeled tx cost): "
          f"min={b['min']:.0f}, avg={b['avg']:.0f}, "
          f"max={b['max']:.0f} (start {INITIAL_BATTERY})")

    loop_nodes = router.verify_loop_free()
    if loop_nodes:
        print(f"WARNING: broken chains at nodes {loop_nodes}")
    else:
        print("Loop-free check: all parent chains terminate at the gateway.")

    tag = f"{scenarios.SCENARIO}_{method}_seed{SEED}"
    msg_path = os.path.join(DATA_DIR, f"{tag}_messages.csv")
    switch_path = os.path.join(DATA_DIR, f"{tag}_switches.csv")
    logger.save(msg_path)
    save_switches(switch_path, router.switch_events)
    print(f"Log: {msg_path}")
    print(f"Switch log: {switch_path}")

    if hasattr(router, "predictive_decisions"):
        import csv
        dec_path = os.path.join(DATA_DIR, f"{tag}_predictive_decisions.csv")
        with open(dec_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["time_s", "node", "current_parent", "evaluated_cand", "final_target",
                        "pred_etx_current", "pred_etx_cand",
                        "meas_etx_current", "meas_etx_cand",
                        "meas_cost_current", "meas_cost_cand",
                        "pred_cost_current", "pred_cost_cand",
                        "urgency", "benefit", "cost", "net",
                        "decision", "reason",
                        "measured_hysteresis_would_fire"])
            w.writerows(router.predictive_decisions)
        print(f"Predictive decisions: {dec_path}")


    if mqtt_client is not None:
        mqtt_client.loop_stop()
        mqtt_client.disconnect()


if __name__ == "__main__":
    import sys
    method = sys.argv[1] if len(sys.argv) > 1 else "mrhof"
    run(method=method)