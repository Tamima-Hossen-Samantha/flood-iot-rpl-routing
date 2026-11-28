"""Streamlit dashboard for flood-monitoring RPL routing comparison.

Stage 1 features:
- Preset scenario selection (stable, single-link, all-links, sensor-death)
- Seed selection
- Side-by-side run of MRHOF vs Predictive on same seed/scenario
- Topology visualization
- Alarm counters, switch counts, operational-sensor count
- MQTT broker status

Stage 2 (next): any-sensor weaken/kill with start-time control.
"""

import importlib
import io
import os
import sys
import contextlib
import matplotlib.pyplot as plt
import streamlit as st

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
sys.path.insert(0, SRC_DIR)

st.set_page_config(
    page_title="Flood-IoT RPL Routing",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------- Sidebar ----------
st.sidebar.title("Flood-IoT RPL Routing")
st.sidebar.markdown("**Course project demo**")
st.sidebar.markdown("---")

scenario = st.sidebar.selectbox(
    "Scenario",
    ["stable", "single-link", "all-links", "sensor-death"],
    index=1,
)
seed = st.sidebar.number_input("Seed", min_value=42, max_value=200, value=42)

st.sidebar.markdown("---")
st.sidebar.markdown("**MQTT broker**")
try:
    import paho.mqtt.client as mqtt
    probe = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    probe.connect("localhost", 1883, keepalive=5)
    probe.disconnect()
    st.sidebar.success("Connected to localhost:1883")
except Exception as e:
    st.sidebar.error(f"Broker not reachable: {e}")

run_clicked = st.sidebar.button("Run both methods", type="primary", use_container_width=True)


# ---------- Sim runner ----------
def reload_sim_chain():
    for mod in ['sim', 'traffic', 'routing', 'routing_predictive',
                'probing', 'battery', 'network', 'dodag',
                'logging_utils', 'scenarios', 'config']:
        sys.modules.pop(mod, None)


@st.cache_data(show_spinner=False)
def run_one(method: str, scn: str, sd: int):
    """Run one sim.run() and return stats + topology + switches."""
    reload_sim_chain()
    import config as _cfg
    _cfg.SEED = sd
    import scenarios as _scn
    _scn.SCENARIO = scn
    import sim

    with contextlib.redirect_stdout(io.StringIO()):
        # Patch sim.run to return stats; we call pieces directly instead
        import simpy
        import random
        from network import make_network
        from dodag import build_dodag
        from battery import BatteryManager
        from routing import Router
        from routing_predictive import PredictiveRouter
        from probing import Prober
        from traffic import TrafficManager
        from logging_utils import MessageLogger
        from config import SIM_DURATION_S, DRAIN_TIME_S

        env = simpy.Environment()
        rng_traffic = random.Random(sd)
        rng_link = random.Random(sd + 1)
        rng_data = random.Random(sd + 2)

        nodes = make_network(n_random=25, n_far=5, seed=sd)
        initial_dodag = build_dodag(nodes)
        by_id = {n.node_id: n for n in nodes}
        queues = {n.node_id: simpy.Store(env) for n in nodes}

        if method == "predictive":
            router = PredictiveRouter(nodes, by_id, initial_dodag, rng_link, None)
        else:
            router = Router(nodes, by_id, initial_dodag, rng_link, None)
        battery = BatteryManager(nodes, by_id, router.parent, router.rank)
        router.battery = battery

        effective_etx = _scn.make_effective_etx(env, router.initial_parent)
        prober = Prober(nodes, by_id, router, battery, rng_link, effective_etx)
        logger = MessageLogger()
        log_fn = logger.make_log_fn(env)
        traffic = TrafficManager(nodes, by_id, router, battery, queues,
                                  rng_traffic, rng_data, effective_etx,
                                  log_fn, lambda *a, **k: None)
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

    # Collect results
    stats = dict(traffic.stats)
    total_alarms = stats["alarms_generated"]
    miss_rate = (stats["alarms_late"] + stats["alarms_lost"]) / total_alarms if total_alarms else 0
    node_coords = [(n.node_id, n.x, n.y, n.is_gateway) for n in nodes]
    parent_map = {nid: p for nid, p in router.parent.items()}
    dead = list(battery.dead_sensors)
    switches = router.total_switches
    operational = sum(1 for n in nodes
                      if not n.is_gateway and n.node_id not in battery.dead_sensors)

    return {
        "stats": stats,
        "miss_rate": miss_rate,
        "node_coords": node_coords,
        "parent_map": parent_map,
        "dead_sensors": dead,
        "switches": switches,
        "operational": operational,
        "total_sensors": sum(1 for n in nodes if not n.is_gateway),
    }


# ---------- Rendering helpers ----------
def render_topology(result, title):
    fig, ax = plt.subplots(figsize=(5, 5))
    coords = {nid: (x, y) for nid, x, y, _ in result["node_coords"]}
    is_gw = {nid: gw for nid, _, _, gw in result["node_coords"]}
    dead = set(result["dead_sensors"])

    # Draw edges (parent links)
    for sensor_id, parent_id in result["parent_map"].items():
        if parent_id is None:
            continue
        if sensor_id not in coords or parent_id not in coords:
            continue
        x1, y1 = coords[sensor_id]
        x2, y2 = coords[parent_id]
        ax.plot([x1, x2], [y1, y2], color="#aaaaaa", linewidth=0.8, zorder=1)

    # Draw nodes
    for nid, (x, y) in coords.items():
        if is_gw[nid]:
            ax.scatter(x, y, s=180, c="#2b8a3e", marker="s", zorder=3, edgecolors="black", linewidth=1)
            ax.text(x, y - 10, "GW", ha="center", fontsize=8, fontweight="bold")
        elif nid in dead:
            ax.scatter(x, y, s=80, c="#c92a2a", marker="x", zorder=3, linewidth=2)
            ax.text(x, y + 6, str(nid), ha="center", fontsize=7, color="#c92a2a")
        else:
            ax.scatter(x, y, s=60, c="#4dabf7", zorder=2, edgecolors="black", linewidth=0.5)
            ax.text(x, y + 6, str(nid), ha="center", fontsize=7)

    ax.set_title(title, fontsize=10)
    ax.set_aspect("equal")
    ax.grid(True, linestyle=":", alpha=0.4)
    return fig


def render_metrics(result, label):
    s = result["stats"]
    total_a = s["alarms_generated"] or 1
    c1, c2, c3 = st.columns(3)
    c1.metric("Alarm miss", f"{result['miss_rate']*100:.1f}%")
    c2.metric("On time", f"{s['alarms_on_time']}/{s['alarms_generated']}")
    c3.metric("Lost", s["alarms_lost"])
    c1, c2, c3 = st.columns(3)
    c1.metric("Parent switches", result["switches"])
    c2.metric("Operational", f"{result['operational']}/{result['total_sensors']}")
    c3.metric("Routine deliv", f"{s['routine_delivered']}/{s['routine_generated']}")


# ---------- Main panel ----------
st.title("MRHOF vs Predictive — side-by-side comparison")
st.caption(f"Scenario: `{scenario}` · Seed: `{seed}` · Both methods share identical RNG seeds and topology.")

if run_clicked:
    with st.spinner("Running both methods..."):
        mrhof_result = run_one("mrhof", scenario, seed)
        pred_result = run_one("predictive", scenario, seed)

    diff_pp = (pred_result["miss_rate"] - mrhof_result["miss_rate"]) * 100
    if diff_pp < 0:
        st.success(f"Predictive wins by {-diff_pp:.2f} pp on this seed.")
    elif diff_pp > 0:
        st.warning(f"MRHOF wins by {diff_pp:.2f} pp on this seed.")
    else:
        st.info("Tie on this seed.")

    col_m, col_p = st.columns(2)
    with col_m:
        st.subheader("MRHOF (baseline)")
        render_metrics(mrhof_result, "MRHOF")
        st.pyplot(render_topology(mrhof_result, "MRHOF final routing"))
    with col_p:
        st.subheader("Predictive (our method)")
        render_metrics(pred_result, "Predictive")
        st.pyplot(render_topology(pred_result, "Predictive final routing"))
else:
    st.info("Pick a scenario and seed in the sidebar, then click **Run both methods**.")
    st.markdown("""
**Preset scenarios:**
- `stable` — no degradation, baseline check
- `single-link` — sensor 17's parent link degrades over t=60..180s, flood model active
- `all-links` — all of sensor 17's outgoing links degrade, flood model active
- `sensor-death` — sensor 17 dies at t=150

Stage 2 coming next: pick any sensor, apply weaken or kill action at any time.
""")