"""Flood sensor network: routing test bench (Streamlit).

    streamlit run dashboard/app.py

Click a sensor on the network map to weaken its links or kill it. Events can
be combined, every traffic and routing knob that matters is in the sidebar,
and any set of routing methods runs on the same deployment.
"""

from __future__ import annotations

import csv
import hashlib
import io
import os
import sys
import time
from collections import defaultdict

import altair as alt
import pandas as pd
import streamlit as st

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import config
import scenarios as scn
import sim
from dodag import build_dodag, link_etx
from event_metric import initial_subtree
from live_feed import LiveFeed, broker_available
from network import make_network
from routing_baselines import mrhof_with_threshold
from traffic import FLOOD_LEAD_TIME_S

SIM_END = config.SIM_DURATION_S

st.set_page_config(page_title="Flood sensor test bench", layout="wide",
                   initial_sidebar_state="expanded")

st.markdown("""
<style>
  .block-container {padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1500px;}
  h1, h2, h3 {font-weight: 600; letter-spacing: -0.01em;}
  [data-testid="stMetricValue"] {font-size: 1.35rem;}
  [data-testid="stSidebar"] h3 {font-size: 0.95rem; text-transform: uppercase;
                                 letter-spacing: 0.05em; color: #51606f; margin-top: 0.8rem;}
  .tb-header {border-bottom: 1px solid #d9dee3; padding-bottom: 0.5rem; margin-bottom: 0.8rem;}
  .tb-header .title {font-size: 1.45rem; font-weight: 600; color: #1d2733;}
  .tb-header .sub {font-size: 0.88rem; color: #5c6b7a;}
  .tb-box {border: 1px solid #d9dee3; border-radius: 4px; padding: 0.7rem 0.9rem;
           background: #fafbfc; font-size: 0.9rem;}
  .tb-muted {color: #6b7785; font-size: 0.85rem;}
</style>
""", unsafe_allow_html=True)

METHOD_LABELS = {
    "mrhof": "MRHOF",
    "mrhof_tuned": "MRHOF tuned (0.5)",
    "mrhof_custom": "MRHOF custom",
    "predictive": "Predictive",
    "reactive": "Reactive",
    "trend": "Trend",
    "reliability": "Reliability*",
}
ACTIONS = {
    "weaken-parent": "Weaken link to its parent",
    "weaken-all": "Weaken all its outgoing links",
    "kill": "Kill sensor",
}
STATUS_COLORS = {"on_time": "#2f7d32", "late": "#d98c00", "lost": "#c0392b",
                 "suppressed": "#8a949e"}

ss = st.session_state
ss.setdefault("events", [scn.preset("single-link")])   # list[ScenarioConfig]
ss.setdefault("selected", 17)
# DASHBOARD_SELECTION_UPDATE
ss.setdefault("active_tab", "Scenario")
ss["sensor_picker"] = int(ss.selected)


def sync_sensor():
    value = st.session_state.get("sensor_picker")
    if value is not None:
        st.session_state.selected = int(value)



# =========================================================== data helpers
@st.cache_data(show_spinner=False)
def network_preview(seed: int) -> dict:
    nodes = make_network(n_random=25, n_far=5, seed=seed)
    d = build_dodag(nodes)
    children = defaultdict(list)
    for nid, info in d.items():
        if info["parent"] is not None:
            children[info["parent"]].append(nid)
    hops = {}
    for n in nodes:
        h, cur = 0, n.node_id
        while d[cur]["parent"] is not None:
            h, cur = h + 1, d[cur]["parent"]
        hops[n.node_id] = h
    return {
        "nodes": [(n.node_id, n.x, n.y, n.is_gateway) for n in nodes],
        "neighbors": {n.node_id: list(n.neighbors) for n in nodes},
        "parent": {nid: info["parent"] for nid, info in d.items()},
        "rank": {nid: info["rank"] for nid, info in d.items()},
        "children": dict(children), "hops": hops,
    }


def event_window(cfg: scn.ScenarioConfig) -> tuple[float, float]:
    fw = scn.flood_window(cfg, FLOOD_LEAD_TIME_S)
    if fw:
        return fw
    if cfg.action == "kill":
        return (max(0.0, cfg.start_s - 30.0), float(SIM_END))
    return (0.0, float(SIM_END))


def simulate(seed, cfg, method, routine, alarm_scale, deadline, custom_h) -> dict:
    if method == "mrhof_custom":
        sim.METHODS["mrhof_custom"] = mrhof_with_threshold(custom_h)
    r = sim.run(seed=seed, scenario=cfg, method=method, routine_interval_s=routine,
                alarm_rate_scale=alarm_scale, alarm_deadline_s=deadline)
    primary = scn.events(cfg)[0]
    cohort = initial_subtree(r.initial_parent, primary.target)
    w0, w1 = event_window(primary)
    outcomes = r.alarm_outcomes()
    per_sensor = defaultdict(lambda: {"alarms": 0, "missed": 0})
    for (s, _g), status in outcomes.items():
        per_sensor[s]["alarms"] += 1
        per_sensor[s]["missed"] += status != "on_time"
    cohort_alarms = [v for k, v in outcomes.items() if k[0] in cohort and w0 <= float(k[1]) < w1]
    return {
        "method": method, "stats": r.stats, "miss": r.alarm_miss_rate,
        "offered_miss": r.offered_alarm_miss_rate, "routine": r.routine_delivery_rate,
        "switches": r.total_switches, "energy": r.energy_used,
        "operational": r.operational_sensors, "total": r.battery["total"],
        "dead": r.dead_sensors, "initial_parent": r.initial_parent,
        "final_parent": r.final_parent,
        "switch_events": [(float(e[0]), int(e[1]), e[2], e[3], e[11]) for e in r.switch_events],
        "alarms": sorted((int(k[0]), float(k[1]), v) for k, v in outcomes.items()),
        "per_sensor": dict(per_sensor), "cohort": sorted(cohort), "window": (w0, w1),
        "cohort_n": len(cohort_alarms),
        "cohort_miss": sum(1 for v in cohort_alarms if v != "on_time"),
        "broken": r.broken_chains,
        "fingerprint": hashlib.sha256(repr((r.messages, r.switch_events)).encode()).hexdigest()[:12],
    }


@st.cache_data(show_spinner=False, max_entries=96)
def simulate_cached(seed, cfg, method, routine, alarm_scale, deadline, custom_h):
    return simulate(seed, cfg, method, routine, alarm_scale, deadline, custom_h)


def parents_at(res: dict, t: float) -> dict:
    p = dict(res["initial_parent"])
    for when, node, _old, new, _why in res["switch_events"]:
        if when > t:
            break
        p[node] = int(new) if new != "" else None
    return p


class _Env:
    def __init__(self, now):
        self.now = now


def link_factor(seed: int, cfg, t: float) -> dict:
    """{(a, b): true ETX / base ETX} for links affected at time t."""
    nodes = make_network(n_random=25, n_far=5, seed=seed)
    by_id = {n.node_id: n for n in nodes}
    init = {nid: info["parent"] for nid, info in build_dodag(nodes).items()}
    f = scn.make_effective_etx(_Env(t), cfg, init)
    out = {}
    targets = {e.target for e in scn.events(cfg) if e.action != "none"}
    for a in targets:
        for b in by_id[a].neighbors:
            for x, y in ((a, b), (b, a)):
                ratio = f(by_id[x], by_id[y]) / link_etx(by_id[x], by_id[y])
                if abs(ratio - 1.0) > 1e-9:
                    out[(x, y)] = ratio
    return out


# =========================================================== map drawing
def map_chart(net: dict, parent: dict, events: list, selected: int | None,
              dead: set = frozenset(), factors: dict | None = None,
              height: int = 520, pick: bool = True):
    xy = {n[0]: (n[1], n[2]) for n in net["nodes"]}
    gw = {n[0] for n in net["nodes"] if n[3]}
    ev_by_target = defaultdict(list)
    for e in events:
        if e.action != "none":
            ev_by_target[e.target].append(e.action)

    rows, seen = [], set()
    for a, nbs in net["neighbors"].items():
        for b in nbs:
            k = tuple(sorted((a, b)))
            if k in seen:
                continue
            seen.add(k)
            for n in k:
                rows.append({"edge": f"{k[0]}-{k[1]}", "x": xy[n][0], "y": xy[n][1]})
    base_links = alt.Chart(pd.DataFrame(rows)).mark_line(color="#e3e7eb", strokeWidth=0.8) \
        .encode(x=alt.X("x:Q", axis=None, scale=alt.Scale(zero=False)),
                y=alt.Y("y:Q", axis=None, scale=alt.Scale(zero=False)), detail="edge:N")

    prow = []
    for child, par in parent.items():
        if par is None or child not in xy or par not in xy:
            continue
        f = (factors or {}).get((child, par), 1.0)
        state = "dead" if f >= 100 else ("degraded" if f > 1.05 else "ok")
        for n in (child, par):
            prow.append({"edge": f"{child}>{par}", "x": xy[n][0], "y": xy[n][1],
                         "state": state, "factor": round(f, 2)})
    tree = alt.Chart(pd.DataFrame(prow)).mark_line(strokeWidth=2) \
        .encode(x="x:Q", y="y:Q", detail="edge:N",
                color=alt.Color("state:N", legend=None,
                                scale=alt.Scale(domain=["ok", "degraded", "dead"],
                                                range=["#6b7c8f", "#e67e22", "#c0392b"])))

    nrows = []
    for nid, (x, y) in xy.items():
        if nid in gw:
            role = "gateway"
        elif nid in dead:
            role = "dead"
        elif "kill" in ev_by_target.get(nid, []):
            role = "kill event"
        elif ev_by_target.get(nid):
            role = "weaken event"
        else:
            role = "sensor"
        nrows.append({"node": nid, "x": x, "y": y, "role": role,
                      "label": "GW" if nid in gw else str(nid),
                      "selected": nid == selected,
                      "parent": "-" if parent.get(nid) is None else
                                ("gateway" if parent.get(nid) == 0 else str(parent.get(nid))),
                      "hops": net["hops"].get(nid, 0),
                      "events": ", ".join(ev_by_target.get(nid, [])) or "-"})
    ndf = pd.DataFrame(nrows)
    roles = ["sensor", "weaken event", "kill event", "dead", "gateway"]
    colors = ["#4a90c2", "#e67e22", "#c0392b", "#8a949e", "#2f7d32"]
    sel = alt.selection_point(name="pick", fields=["node"], on="click", empty=False)
    nodes = alt.Chart(ndf).mark_circle(stroke="#1d2733", opacity=1).encode(
        x="x:Q", y="y:Q",
        size=alt.condition("datum.selected", alt.value(850), alt.value(190)),
        stroke=alt.condition("datum.selected",
                             alt.value("#d99a00"), alt.value("#1d2733")),
        strokeWidth=alt.condition("datum.selected", alt.value(4.5), alt.value(0.6)),
        color=alt.Color("role:N", scale=alt.Scale(domain=roles, range=colors),
                        legend=alt.Legend(orient="bottom", title=None)),
        tooltip=[alt.Tooltip("node:N", title="Sensor"), alt.Tooltip("parent:N", title="Parent"),
                 alt.Tooltip("hops:Q", title="Hops"), alt.Tooltip("events:N", title="Events")])
    if pick:
        nodes = nodes.add_params(sel)
    labels = alt.Chart(ndf).mark_text(dy=-13, fontSize=10, color="#1d2733") \
        .encode(x="x:Q", y="y:Q", text="label:N")
    return alt.layer(base_links, tree, nodes, labels).resolve_scale(color="independent") \
        .properties(height=height).configure_view(strokeWidth=0)


# =========================================================== sidebar
with st.sidebar:
    st.markdown("### Deployment")
    seed = int(st.number_input("Seed", 1, 10000, 42, 1,
                               help="Controls sensor placement and all randomness."))
    routine = st.radio("Routine reading every", [60.0, 5.0], horizontal=True,
                       format_func=lambda v: f"{v:g} s")

    st.markdown("### Traffic")
    alarm_scale = st.slider("Alarm rate (x normal)", 0.5, 5.0, 1.0, 0.5,
                            help=f"Normal: {config.ALARM_PROB_PER_S:.2f} alarms per sensor per second.")
    deadline = st.slider("Alarm deadline (s)", 0.1, 5.0, float(config.ALARM_DEADLINE_S), 0.1)

    st.markdown("### Methods")
    custom_h = st.slider("Threshold for 'MRHOF custom'", 0.0, 3.0, 1.0, 0.1,
                         help="Path-cost improvement needed before MRHOF custom switches parent.")
    method_keys = list(sim.METHODS) + ["mrhof_custom"]
    method_keys = [m for m in method_keys if not m.startswith("_")]
    methods = st.multiselect("Compare", method_keys, default=["mrhof", "predictive"],
                             format_func=METHOD_LABELS.get)
    st.caption("Reliability (marked with an asterisk) is an exploratory comparison, "
               "not the proposed method.")

    st.markdown("### Run")
    c1, c2 = st.columns(2)
    run_clicked = c1.button("Run", type="primary", width="stretch")
    replay_clicked = c2.button("Replay", width="stretch",
                               help="Rerun the last run from scratch and check it is identical.")
    broker_ok = broker_available(timeout=0.4)
    st.caption(f"MQTT broker {config.BROKER}:{config.PORT}: "
               f"{'connected' if broker_ok else 'not reachable (live feed uses local delivery)'}")

cfg = scn.multi(ss.events) if ss.events else scn.preset("stable")
params = dict(seed=seed, routine=routine, alarm_scale=alarm_scale, deadline=deadline,
              custom_h=custom_h)

if run_clicked:
    if not methods:
        st.sidebar.error("Select at least one method.")
    else:
        ss.last = dict(params, cfg=cfg, methods=list(methods))
        with st.spinner("Simulating"):
            ss.results = [simulate_cached(seed, cfg, m, routine, alarm_scale, deadline, custom_h)
                          for m in methods]
        ss.replay = None
        ss.active_tab = "Results"
if replay_clicked and "last" in ss:
    L = ss.last
    with st.spinner("Replaying from scratch"):
        fresh = [simulate(L["seed"], L["cfg"], m, L["routine"], L["alarm_scale"],
                          L["deadline"], L["custom_h"]) for m in L["methods"]]
    ss.replay = [(a["method"], a["fingerprint"], b["fingerprint"])
                 for a, b in zip(ss.results, fresh)]
    ss.active_tab = "Results"

# =========================================================== header
st.markdown(
    '<div class="tb-header"><div class="title">Flood sensor network: routing test bench</div>',
    # '<div class="sub">30 water-level sensors, 1 gateway, RPL routing, MQTT delivery. '
    # 'All methods run on the same deployment and the same random draws.</div></div>',
    unsafe_allow_html=True)

t_scn, t_res, t_time, t_live, t_eval = st.tabs(
    ["Scenario", "Results", "Routing over time", "Live MQTT", "Evaluation"],
    key="active_tab", on_change="rerun")

net = network_preview(seed)

# =========================================================== scenario tab
with t_scn:
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.markdown("**Network** · click a sensor to select it")
        ev = st.altair_chart(map_chart(net, net["parent"], ss.events, ss.selected),
                             on_select="rerun", key=f"map_{seed}_{ss.selected}", width="stretch")
        picked = (ev.selection.get("pick") or []) if ev else []
        click = int(picked[0]["node"]) if picked else None
        if click is not None and click != 0 and click != int(ss.selected):
            ss.selected = click
            ss.sensor_picker = click
            st.rerun()
        st.caption(f"Selected sensor: {ss.selected} — gold outline on the map.")
        st.markdown('<span class="tb-muted">Lines: grey = radio range, dark = initial parent '
                    'tree. Orange = has a weaken event, red = has a kill event.</span>',
                    unsafe_allow_html=True)

    with right:
        s_id = int(st.number_input("Selected sensor", 1, 30, step=1,
                                   key="sensor_picker", on_change=sync_sensor))
        ss.selected = s_id
        par = net["parent"].get(s_id)
        sub = len(initial_subtree(net["parent"], s_id)) - 1
        st.markdown(
            f'<div class="tb-box"><b>Sensor {s_id}</b><br>'
            f'Parent: {"gateway" if par == 0 else par} · hops to gateway: {net["hops"][s_id]} · '
            f'path ETX: {net["rank"][s_id]:.2f}<br>'
            f'Neighbours: {", ".join(map(str, sorted(net["neighbors"][s_id])))}<br>'
            f'Sensors routing through it: {sub}</div>', unsafe_allow_html=True)

        action = st.radio("Action", list(ACTIONS), format_func=ACTIONS.get, key="action")
        if action == "kill":
            t_start = st.slider("Dies at (s)", 0, SIM_END - 5, 150, 5)
            new_ev = scn.custom("kill", target=s_id, start_s=t_start)
        else:
            t_start, t_end = st.slider("Degrades from / to (s)", 0, SIM_END, (60, 180), 5)
            if t_end <= t_start:
                t_end = min(SIM_END, t_start + 5)
            mult = st.slider("Link ETX multiplier reached at the end", 1.5, 10.0, 4.0, 0.5)
            flood = st.checkbox("Rising water at this sensor (flood model)", value=True,
                                help="Water rises from 40 s before degradation; alarm rate x4.")
            new_ev = scn.custom(action, target=s_id, start_s=t_start, end_s=t_end,
                                multiplier=mult, flood=flood)
        b1, b2 = st.columns(2)
        if b1.button("Add event", type="primary", width="stretch"):
            ss.events = [e for e in ss.events if e.action != "none"] + [new_ev]
            st.rerun()
        if b2.button("Clear all events", width="stretch"):
            ss.events = []
            st.rerun()

        preset = st.selectbox("Or load a preset", ["-"] + list(scn.PRESETS))
        if preset != "-" and st.button(f"Load '{preset}'"):
            ss.events = [] if preset == "stable" else [scn.preset(preset)]
            ss.selected = 17
            st.rerun()

    st.markdown("**Events in this scenario**")
    real = [e for e in ss.events if e.action != "none"]
    if not real:
        st.markdown('<span class="tb-muted">None: the network runs undisturbed (stable).</span>',
                    unsafe_allow_html=True)
    for i, e in enumerate(real):
        c = st.columns([6, 1])
        what = (f"sensor {e.target} dies at {e.start_s:g} s" if e.action == "kill" else
                f"sensor {e.target}: {ACTIONS[e.action].lower()}, x{e.multiplier:g} over "
                f"{e.start_s:g}-{e.end_s:g} s{', flood' if e.flood else ''}")
        c[0].markdown(f"{i + 1}. {what}" + (" *(primary: used for the cohort metric)*" if i == 0 else ""))
        if c[1].button("Remove", key=f"rm_{i}"):
            ss.events = real[:i] + real[i + 1:]
            st.rerun()
    st.markdown(f'<span class="tb-muted">Press <b>Run</b> in the sidebar. '
                f'Methods: {", ".join(METHOD_LABELS[m] for m in methods) or "none selected"}.</span>',
                unsafe_allow_html=True)

have = bool(ss.get("results"))
last = ss.get("last", {})

# =========================================================== results tab
with t_res:
    if not have:
        st.markdown("Build a scenario and press **Run**.")
    else:
        st.markdown(f"**{scn.describe(last['cfg'])}** · seed {last['seed']} · "
                    f"routine {last['routine']:g} s · alarm rate x{last['alarm_scale']:g} · "
                    f"deadline {last['deadline']:g} s")
        if ss.get("replay"):
            same = all(a == b for _, a, b in ss.replay)
            msg = ("Replay from scratch gave identical results" if same else
                   "Replay gave DIFFERENT results") + " (" + \
                  ", ".join(f"{METHOD_LABELS[m]} {a}/{b}" for m, a, b in ss.replay) + ")"
            (st.success if same else st.error)(msg)
        res0 = ss.results[0]
        rows = []
        for r in ss.results:
            s = r["stats"]
            rows.append({
                "Method": METHOD_LABELS[r["method"]],
                "Alarm miss %": round(100 * r["miss"], 1),
                "Incl. dead-sensor alarms %": round(100 * r["offered_miss"], 1),
                f"Affected area miss ({r['window'][0]:g}-{r['window'][1]:g} s)":
                    f"{r['cohort_miss']}/{r['cohort_n']}",
                "On time": s["alarms_on_time"], "Late": s["alarms_late"],
                "Lost": s["alarms_lost"], "Not sent (dead)": s["alarms_suppressed"],
                "Routine delivered %": round(100 * r["routine"], 1),
                "Parent switches": r["switches"], "Energy": round(r["energy"]),
                "Sensors alive": f"{r['operational']}/{r['total']}",
            })
        df = pd.DataFrame(rows)
        st.dataframe(df, hide_index=True, width="stretch")
        st.download_button("Download table (CSV)", df.to_csv(index=False).encode(),
                           file_name=f"run_seed{last['seed']}.csv", mime="text/csv")

        c1, c2 = st.columns(2)
        bars = pd.DataFrame([{"Method": METHOD_LABELS[r["method"]],
                              "Alarm miss %": 100 * r["miss"], "Parent switches": r["switches"]}
                             for r in ss.results])
        c1.altair_chart(alt.Chart(bars).mark_bar(color="#1f4e79").encode(
            x=alt.X("Method:N", sort=None, title=None), y="Alarm miss %:Q",
            tooltip=["Method", alt.Tooltip("Alarm miss %:Q", format=".1f")]).properties(height=240),
            width="stretch")
        c2.altair_chart(alt.Chart(bars).mark_bar(color="#7a8b9c").encode(
            x=alt.X("Method:N", sort=None, title=None), y="Parent switches:Q").properties(height=240),
            width="stretch")
        st.markdown(f'<span class="tb-muted">Affected area = sensor {scn.events(last["cfg"])[0].target} '
                    f'and the sensors that routed through it at the start: {res0["cohort"]}. '
                    'One seed is one deployment; single-run differences are noisy. '
                    'The Evaluation tab has the 30-deployment results.</span>',
                    unsafe_allow_html=True)

        with st.expander("Per-sensor alarms"):
            ids = sorted({s for r in ss.results for s in r["per_sensor"]})
            per = []
            for s_ in ids:
                row = {"Sensor": s_}
                for r in ss.results:
                    d = r["per_sensor"].get(s_, {"alarms": 0, "missed": 0})
                    row[f"{METHOD_LABELS[r['method']]} missed"] = f"{d['missed']}/{d['alarms']}"
                per.append(row)
            st.dataframe(pd.DataFrame(per), hide_index=True, width="stretch")

# =========================================================== time tab
with t_time:
    if not have:
        st.markdown("Run a scenario first.")
    else:
        t_now = st.slider("Simulation time (s)", 0, SIM_END, 120, 5)
        fac = link_factor(last["seed"], last["cfg"], t_now)
        dead_now = {e.target for e in scn.events(last["cfg"])
                    if e.action == "kill" and t_now >= e.start_s}
        lnet = network_preview(last["seed"])
        cols = st.columns(min(2, len(ss.results)))
        for i, r in enumerate(ss.results):
            p = parents_at(r, t_now)
            n_sw = sum(1 for e in r["switch_events"] if e[0] <= t_now)
            with cols[i % len(cols)]:
                st.markdown(f"**{METHOD_LABELS[r['method']]}** · {n_sw} switches so far")
                st.altair_chart(map_chart(lnet, p, scn.events(last["cfg"]), None, dead=dead_now,
                                          factors=fac, height=380, pick=False), width="stretch")
        st.markdown('<span class="tb-muted">Parent links: grey = normal, orange = degraded '
                    'at this moment, red = dead.</span>', unsafe_allow_html=True)

        target = scn.events(last["cfg"])[0].target
        pts = []
        for r in ss.results:
            for s_, g, status in r["alarms"]:
                if s_ == target:
                    pts.append({"Method": METHOD_LABELS[r["method"]], "t": g, "Alarm": status})
        sw = [{"Method": METHOD_LABELS[r["method"]], "t": e[0]}
              for r in ss.results for e in r["switch_events"] if e[1] == target]
        if pts or sw:
            dots = alt.Chart(pd.DataFrame(pts or [{"Method": "", "t": 0, "Alarm": "on_time"}])) \
                .mark_circle(size=70).encode(
                    x=alt.X("t:Q", title="time (s)", scale=alt.Scale(domain=[0, SIM_END])),
                    y=alt.Y("Method:N", title=None),
                    color=alt.Color("Alarm:N", scale=alt.Scale(domain=list(STATUS_COLORS),
                                                               range=list(STATUS_COLORS.values()))))
            layers = [dots]
            if sw:
                layers.append(alt.Chart(pd.DataFrame(sw)).mark_tick(
                    color="#1f4e79", thickness=2, size=22).encode(x="t:Q", y="Method:N"))
            rule = alt.Chart(pd.DataFrame([{"t": t_now}])).mark_rule(
                color="#1d2733", strokeDash=[4, 3]).encode(x="t:Q")
            st.markdown(f"**Sensor {target}: alarms (dots) and parent switches (blue ticks)**")
            st.altair_chart(alt.layer(*layers, rule).properties(height=60 + 45 * len(ss.results)),
                            width="stretch")

# =========================================================== live tab
with t_live:
    st.markdown("Runs the current scenario at watchable speed. Every message that reaches the "
                "gateway is published to the broker on `flood/<run>/<method>/sensor<id>/<type>`, "
                "and the table is filled by a subscriber, so it shows what the broker received.")
    c1, c2, c3 = st.columns([2, 3, 2])
    speed = c1.select_slider("Duration of the 300 s run", [0.02, 0.05, 0.1, 0.2], 0.05,
                             format_func=lambda f: f"{300 * f:.0f} s")
    live_methods = c2.multiselect("Methods", [m for m in method_keys if m != "mrhof_custom"],
                                  default=[m for m in methods if m != "mrhof_custom"][:2] or ["mrhof"],
                                  format_func=METHOD_LABELS.get, key="live_methods")
    only_alarms = c3.checkbox("Alarms only", value=True)
    if st.button("Start live run", type="primary"):
        if "feed" in ss:
            ss.feed.stop_subscriber()
        ss.feed = LiveFeed()
        ss.feed.start(seed, cfg, live_methods, routine, factor=speed)

    @st.fragment(run_every=1.0)
    def live_panel():
        feed = ss.get("feed")
        if feed is None:
            st.markdown('<span class="tb-muted">Not running.</span>', unsafe_allow_html=True)
            return
        msgs, counts = feed.snapshot(300)
        state = "finished" if feed.finished else f"running, {time.time() - feed.started_at:.0f} s"
        st.markdown(f"Run `{feed.run_id}` · via **{feed.source}** · {state}")
        cols = st.columns(max(1, len(counts)))
        for col, (m, c) in zip(cols, counts.items()):
            col.metric(METHOD_LABELS.get(m, m), f"{c['alarm_on_time']} alarms on time",
                       f"{c['alarm_late']} late, {c['routine']} routine", delta_color="off")
        if only_alarms:
            msgs = [m for m in msgs if m["type"] == "alarm"]
        if msgs:
            st.dataframe(pd.DataFrame([{
                "sim time (s)": m["sim_time_s"], "method": METHOD_LABELS.get(m["method"], m["method"]),
                "sensor": m["sensor_id"], "type": m["type"], "status": m["status"],
                "water (m)": m["water_level"], "latency (ms)": m["latency_ms"], "hops": m["hops"]}
                for m in msgs[:30]]), hide_index=True, width="stretch")
        for e in feed.errors[-3:]:
            st.error(e)
        if feed.finished:
            feed.stop_subscriber()

    live_panel()

# =========================================================== evaluation tab
with t_eval:
    st.markdown("**Held-out evaluation, seeds 72-101 (locked plan)**")
    folder = next((p for p in (os.path.join(PROJECT_ROOT, "results", "confirm_heldout_72_101"),
                               os.path.join(PROJECT_ROOT, "data", "experiments", "confirm_heldout_72_101"))
                   if os.path.exists(os.path.join(p, "confirmatory.csv"))), None)
    if folder is None:
        st.markdown("No held-out results found. See `docs/evaluation_plan.md`.")
    else:
        with open(os.path.join(folder, "confirmatory.csv"), encoding="utf-8") as f:
            conf = list(csv.DictReader(f))
        st.markdown("Primary endpoint: alarms from sensor 17 and the sensors routing through it, "
                    "generated during 20-180 s, single-link scenario, 60 s readings. "
                    "Difference = predictive minus baseline (negative = predictive missed fewer). "
                    "Holm correction over the four comparisons.")
        st.dataframe(pd.DataFrame([{
            "Predictive vs": METHOD_LABELS.get(r["baseline"], r["baseline"]),
            "Baseline miss %": float(r["baseline_miss_pct"]),
            "Predictive miss %": float(r["method_miss_pct"]),
            "Difference (pp)": float(r["diff_pp"]),
            "95% CI": f"{float(r['ci95_low_pp']):+.2f} to {float(r['ci95_high_pp']):+.2f}",
            "p (Holm)": float(r["p_holm"]), "Significant": r["significant_holm_0.05"],
            "Switches (base / pred)": f"{r['baseline_switches_per_run']} / {r['method_switches_per_run']}",
        } for r in conf]), hide_index=True, width="stretch")
        sec = os.path.join(folder, "secondary.csv")
        if os.path.exists(sec):
            with st.expander("Secondary analyses (descriptive)"):
                st.dataframe(pd.read_csv(sec), hide_index=True, width="stretch")
        st.markdown('<span class="tb-muted">Shown as obtained. Plan: docs/evaluation_plan.md. '
                    'Deviation record: docs/deviations.md.</span>', unsafe_allow_html=True)
