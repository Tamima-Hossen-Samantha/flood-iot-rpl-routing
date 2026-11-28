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

import os
import sys
import matplotlib
matplotlib.use("Agg")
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
import sim
import scenarios as scn


@st.cache_data(show_spinner=False)
def run_one(method: str, scn_name: str, sd: int):
    """Run one simulation via sim.run() and return plain data for rendering."""
    r = sim.run(seed=sd, scenario=scn.preset(scn_name), method=method)
    return {
        "stats": r.stats,
        "miss_rate": r.alarm_miss_rate,
        "node_coords": [(nid, x, y, gw) for nid, x, y, gw, _ in r.node_coords],
        "parent_map": r.final_parent,
        "dead_sensors": r.dead_sensors,
        "switches": r.total_switches,
        "operational": r.battery["total"] - len(r.dead_sensors),
        "total_sensors": r.battery["total"],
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