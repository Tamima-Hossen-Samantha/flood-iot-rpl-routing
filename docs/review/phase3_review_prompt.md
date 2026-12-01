# Review request: Phase 3 (dashboard) of the Flood-IoT RPL routing project

Review the dashboard and live-feed code for bugs that could break a live demo.
Be concrete (file:line, how to trigger, fix). No praise. The evaluation is
finished and frozen; do NOT suggest changes to routing methods or analysis.

## Files
- `dashboard/app.py` — Streamlit UI (Streamlit 1.67).
- `src/live_feed.py` — paced simulation threads + MQTT subscriber.
- `src/guard.py` — refuses non-development seeds (outside 42–71) when tracked
  files are uncommitted; wired into `experiments.py`, `event_metric.py`;
  `confirm.py` also refuses when git is unavailable.
- `tests/test_live_feed.py`.

## What the dashboard does
- Sidebar: Preset (4 scenarios, target 17) or Custom: any sensor 1–30; action
  weaken current parent link / weaken all outgoing links / kill; start/end
  slider; ETX multiplier 1.5–10; optional flood model; seed; routine interval
  60 s or 5 s; any subset of the six methods.
- Run: `simulate_cached()` (st.cache_data keyed by seed, scenario tuple,
  method, routine) reduces each `sim.run()` RunResult to plain data.
- Replay: reruns the last configuration WITHOUT cache and compares a SHA-256
  fingerprint of messages + switch events; shows IDENTICAL / DIFFER.
- Tabs: comparison table (alarm miss, offered miss, cohort/window miss,
  lost/late/suppressed, routine delivery, switches, energy, operational);
  topology per method (target red, initial subtree yellow, dead x, dashed
  initial parent); target timeline (alarm fates + switch bars); live MQTT
  feed; held-out results read from results/ or data/experiments/.
- Live feed: `LiveFeed.start()` checks the broker with a socket connect; if up,
  subscribes to `flood/<run_id>/#` and each method thread publishes via
  `sim.make_mqtt_publisher(method, run_id)`; otherwise deliveries go straight
  into the deque. Each method runs `sim.run(realtime_factor=f)` on a simpy
  RealtimeEnvironment (strict=False) in a daemon thread. The panel is an
  `@st.fragment(run_every=1.0)` reading `feed.snapshot()` under a lock.

## Verified
- 134 tests pass. Headless AppTest: preset run, replay (IDENTICAL), custom
  kill on sensor 9, live tab start — no exceptions.
- With a real Mosquitto broker, live-feed counts per method equal the direct
  run's delivered alarms (80) and routine readings (124) for seed 42
  single-link; local mode matches too.

## Check especially
1. Thread safety: deque/dict access from MQTT and sim threads vs the fragment.
2. Starting a second live run while one is running (old threads keep
   publishing to the old run_id — is anything mixed up?).
3. Streamlit reruns: does any widget change accidentally restart work or lose
   `st.session_state`? Does the cached function ever return stale data for a
   different configuration?
4. Custom-scenario edge cases: end == start, kill at t=0, a sensor with no
   alternative parent, target that is the only gateway neighbour.
5. Windows specifics (the demo laptop runs Windows + PowerShell).
