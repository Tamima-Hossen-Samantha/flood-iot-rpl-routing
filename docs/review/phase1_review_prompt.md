# Review request: Phase 1 of the Flood-IoT RPL routing project

You are reviewing a commit in a Python research simulator. Be adversarial.
Your job is to find bugs, broken claims, and anything that would make the
evaluation unfair or wrong. Do not praise; list problems with file:line and a
concrete failure scenario. If something is fine, say so in one line and move on.

## Project context

Final-semester CSE course project (ULAB). Title: "Cost-Aware Predictive Parent
Switching for Reliable MQTT Alarm Delivery in RPL-Based IoT Networks."
SimPy discrete-event simulation of 30 water-level sensors plus 1 gateway on a
200x200 m area, 60 m radio range. RPL DODAG built with Dijkstra on a distance-
based ETX model `ETX(d) = 1 + 2(d/60)^2`. Per-attempt link success probability
is 1/ETX, with up to 4 MAC attempts per hop.

Two routing methods are compared on the same seed:
- `mrhof` (src/routing.py, class Router): dynamic MRHOF, EWMA-measured ETX,
  re-evaluated every 10 s, switch if current path cost minus best >= 1.5.
- `predictive` (src/routing_predictive.py, class PredictiveRouter): adds a
  45 s least-squares ETX slope forecast 30 s ahead (capped at 2x), urgency
  from water state (NORMAL 0, WARNING 0.5, DANGER 0.9; pending alarm forces
  DANGER), and a benefit-vs-cost rule. Switches on MRHOF hysteresis OR
  predicted net benefit > 1.0.

Scenarios (target sensor 17 by default): stable; single-link (target's link to
its initial parent ramps 1x->4x over t=60..180 s); all-links (all outgoing links
of the target ramp the same way); sensor-death (target dies at t=150 s). The two
weaken scenarios also run a flood model at the target: water rises 1.0->3.5 m
from t=20 over 100 s, and the alarm rate is 4x during t=20..180.

## What Phase 1 changed (commit 46bfd88 on branch claude/trusting-galileo-b47afl)

### Problem being fixed
The original simulator drew every link outcome, probe target and alarm coin
from a few shared `random.Random` streams. Once the two methods made any
different decision, every later draw in the whole network shifted, so the
"paired" runs were effectively independent. Measured before the fix on seeds
42-56: ~27% of alarms from sensors outside the target's initial subtree had a
different on-time/not-on-time outcome between methods, even in the stable
scenario (fully independent runs would give ~37.5%).

### Changes
1. `src/crn.py` (new): `keyed_rng(seed, *parts)` returns
   `random.Random("seed|part|part...")` (string seeds are SHA-512 hashed, so
   they are stable across processes and independent of PYTHONHASHSEED).
   `LinkSampler.attempts(etx, max_attempts, *key)` draws up to 4 uniforms from
   a keyed stream.
2. `src/traffic.py`: data transmission key is
   `("data", message_uid, hop, src, dst)` where message_uid =
   `f"{source}-{type}-{generated:.3f}"`. Each sensor has its own traffic RNG
   (alarm coin) and water RNG. The alarm coin is now drawn every second even
   while a sensor is dead, so the alarm schedule never depends on history.
   The scenario is passed in as a `ScenarioConfig` instead of reading module
   globals. Added a hop limit of 64 as a loop guard. Flood parameters unchanged.
3. `src/probing.py`: per-node probe-target RNG; probe outcome key
   `(kind, src, dst, f"{now:.3f}")`. The recovery pool is sorted before choice.
4. `src/routing.py`, `src/routing_predictive.py`: constructors accept an optional
   `link_sampler`; `simulate_attempts(etx, key=None)` uses CRN when a sampler
   and key are given, otherwise falls back to the old `rng_link` stream (kept so
   `controlled_mechanism_test.py` and `persistence_ablation.py` run unchanged).
   **No change to decision logic.**
5. `src/scenarios.py`: frozen dataclass `ScenarioConfig(name, action, target,
   start_s, end_s, multiplier, flood)`. Actions: none, weaken-parent,
   weaken-all, kill. `preset(name, target)` reproduces the four old scenarios;
   `custom(...)` is for the dashboard. Validation rejects end <= start and
   multiplier < 1.
6. `src/sim.py`: `run(seed, scenario, method, on_deliver=None, save_dir=None,
   realtime_factor=None, verbose=False) -> RunResult`. No module-level state.
   `METHODS` registry. MQTT publishing moved into `make_mqtt_publisher(method,
   run_id, ...)` with topics `flood/<run_id>/<method>/sensor<id>/<type>`.
   Initial measured-ETX noise uses `random.Random(seed + 1)`.
7. `src/experiments.py`, `src/event_metric.py`: call `sim.run()` directly
   (no importlib.reload), take `--start/--count`, write per-alarm outcomes;
   event_metric adds an exact two-sided McNemar test on paired alarms.
   `src/stats_utils.py` holds t critical values, paired t, and McNemar.
8. `dashboard/app.py`: the copied simulation body was replaced with `sim.run()`.
9. Repo hygiene: `.gitignore` and `requirements.txt` were UTF-16 (the
   `.gitignore` even contained a literal PowerShell here-string) so they did not
   work; rewritten as UTF-8. Generated `data/` and `__pycache__/` untracked.
   v1 results moved to `results/v1_exploratory/`. Scripts tied to the old API
   moved to `src/legacy/`.
10. `tests/` (new, 115 tests): topology connected and in range for seeds 42-131;
    scenario ETX at boundary times; CRN determinism; identical alarm schedule
    across methods for all presets; "same route implies same outcome";
    predictive persistence fallback, slope cap, maturity span, cold start.

### Verification already done
- `python -m pytest -q` -> 115 passed.
- After the fix, discordance outside the subtree (seeds 42-56): stable 9.6%,
  single-link 11.8%, all-links 10.0%, sensor-death 9.7%. On seeds 42-51
  stable, all 88 remaining discordant alarms had a different path string
  between methods (that is, a real routing difference, not RNG drift).
- `controlled_mechanism_test.py` still prints +0.58 expected deliveries;
  `persistence_ablation.py` still prints first switch t=110 (full) vs t=140
  (persistence).
- Dev seeds 42-71, per-seed paired t on network-wide alarm miss % (predictive
  minus mrhof): stable -0.04 +/- 1.18 pp, single-link -0.83 +/- 1.45,
  all-links -0.52 +/- 1.30, sensor-death +0.81 +/- 1.05. None significant.
  Before the fix the CI half-widths were 2.15-2.79 pp.

## What to check (in priority order)

1. **CRN correctness.** Can any random draw still depend on event order or on
   the other method's decisions? Look for any remaining shared `random.Random`
   use in the sim path. Is `message_uid` truly unique per message and identical
   across methods? (Two messages from one sensor in the same second: one routine
   plus one alarm is possible, and the type is in the key. Can two of the same
   type collide?) Does the `hop` index in the key create any bias?
2. **Did the refactor change semantics?** Compare old vs new `traffic.py`,
   `probing.py`, `scenarios.py` line by line. The flood window should still be
   [start-40, end) = [20, 180). The single-link ramp should still use the
   *initial* parent. Sensor-death should still make links to and from the
   target ETX 1000 at t >= 150 and drop queued messages.
3. **The alarm coin change.** The coin is now drawn while a sensor is dead
   (draw discarded). Any side effect?
4. **Statistics.** Is `mcnemar_exact` correct (two-sided, exact binomial,
   p capped at 1)? Is the t table right? Is event_metric's per-seed diff
   computed on the same denominator for both methods?
5. **Fairness.** Does anything give one method information the other lacks?
   (Note: predictive reads `sensor_state` and the queue, by design.)
6. **sim.run side effects.** Any global state left? Is it safe to call twice in
   one process (the dashboard does)?
7. **Tests.** Do they test what they claim? Any that could pass vacuously?
8. **Things that should NOT have changed**: SWITCH_BENEFIT_THRESHOLD,
   OVERHEAD_WEIGHT, HYSTERESIS, flood parameters, network.py rejection sampling.
   Confirm they are unchanged.

## Known issues NOT fixed in Phase 1 (do not report as new; do comment if you
## think the planned fix is wrong)

- PredictiveRouter's "symmetric maturity guard" only checks the current parent's
  history (`cur_mature`), not the candidate's, although the comment claims both.
  Planned for Phase 2, to be declared and frozen before the confirmatory run.
- The predictive benefit term compares only first-hop loss and ignores
  candidate rank.
- Switching costs (DIO) only drain battery; nobody's battery runs out in 300 s,
  so switching overhead never affects delivery.
- The no-fault network loses ~24% of alarms (ETX-to-success model compounded
  over 2-4 hops). Late alarms are almost nonexistent, so "deadline miss" is
  effectively loss.
- The target sensor is fixed at 17 for every seed. In 4/30 dev seeds it has no
  lower-rank alternative parent; in seed 54 every sensor routes through it.
- Only one baseline exists. The original proposal promised a reactive
  threshold rule and an RL-Probe-style trend trigger (Phase 2).

## Output format

1. Bugs (file:line, failure scenario, suggested fix), most severe first.
2. Semantic changes vs the old code that were not declared above.
3. Statistical or fairness problems.
4. Weak or vacuous tests.
5. Anything in "Known issues" where you disagree with the planned approach.
