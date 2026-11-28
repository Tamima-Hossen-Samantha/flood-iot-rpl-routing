# Flood-IoT RPL Routing

Simulator and dashboard for a final-semester IoT course project at ULAB.
Compares the standard RPL MRHOF routing protocol against a novel
**cost-aware predictive parent-switching** extension, in the context of a
flood-monitoring wireless sensor network with real MQTT delivery.

## What's in here

- A discrete-event simulator (SimPy) of 30 water-level sensors and one
  gateway, with RPL DODAG routing, probing, battery drain, and real
  MQTT publishing to a local Mosquitto broker.
- Two routing implementations: dynamic MRHOF (baseline, IETF standard)
  and a predictive extension that combines ETX slope forecasting with
  alarm-urgency-weighted switching cost.
- A joint-event flood scenario: during a modelled storm, the affected
  sensor's water level rises while its radio link degrades, with elevated
  alarm probability. Both routing methods see the same schedules on each
  seed.
- A 30-seed × 4-scenario × 2-method evaluation (240 runs) with paired
  statistics.
- A fixed-cohort event-window analyser for a method-neutral narrow metric.
- A controlled minimal-topology mechanism test and persistence ablation
  that decompose the method's lead time into its two contributing parts.
- A Streamlit dashboard for side-by-side comparison on any scenario and
  seed.

## What the results actually say

Honest summary — this is not "my method wins every time":

**Controlled mechanism (verified).** In a minimal two-route topology with
a stable alternative available, the predictive method switches 70 seconds
earlier than measured MRHOF would, decomposed as:
- Urgency-weighted cost reduction alone (persistence baseline): 40 s lead
- Slope forecast on top of urgency: an additional 30 s lead

On 4 injected alarms during the degradation, expected deliveries are 3.72
for predictive vs 3.15 for MRHOF under the retransmission model (+0.58
alarms saved per flood event).

**Random-topology evaluation (30 seeds).** No scenario reaches p<0.05.
Single-link shows directional improvement for the predictive method
(-0.58 pp mean, 17 fewer eligible misses out of 281 in the fixed-cohort
event metric), but confidence intervals cross zero. All-links shows a
directional regression. Variance across seeds is high because many
cohorts have very few alarms in the storm window (median 7).

Conclusion: the mechanism provably works under controlled conditions and
is directionally useful on random flood deployments, but does not reach
statistical significance in this evaluation. The dashboard demonstrates
the end-to-end system working interactively.

## Scenarios

All four support both MRHOF and the predictive method:

| Scenario | What happens |
|---|---|
| `stable` | No degradation. Sanity-check baseline. |
| `single-link` | Sensor 17's parent link ETX ramps 1 → 4× over t=60..180. Flood model active (water rises, alarm rate elevated). |
| `all-links` | All of sensor 17's outgoing links degrade. Flood model active. |
| `sensor-death` | Sensor 17 dies at t=150. Flood model not applied. |

## Running

Requires Python 3.11+, and a Mosquitto broker on `localhost:1883` for the MQTT path.

```powershell
python -m venv flood-iot
.\flood-iot\Scripts\Activate.ps1
pip install -r requirements.txt

# Tests (~5 s)
python -m pytest -q

# Single run: method, scenario, options
python src\sim.py predictive single-link --seed 42
python src\sim.py mrhof sensor-death --seed 50 --save      # write CSVs to data/
python src\sim.py predictive single-link --mqtt            # publish to the broker

# Full paired experiment, all methods (development seeds)
python src\experiments.py --start 42 --count 30 --routine 60 --label dev_42_71_routine60

# Tuned-MRHOF threshold sweep (development seeds only; already done, value frozen)
python src\tune_mrhof.py

# Locked confirmatory evaluation (see docs\evaluation_plan.md)
python src\confirm.py --dry-run     # pipeline check on development seeds
python src\confirm.py               # held-out seeds 72-101, run ONCE after committing the plan

# Event-window metric (per-seed t-test + per-alarm McNemar)
python src\event_metric.py --start 42 --count 30 --methods predictive reactive --baseline mrhof_tuned

# Mechanism diagnostics
python src\controlled_mechanism_test.py
python src\persistence_ablation.py
python src\diagnose_forecast.py

# Dashboard
streamlit run dashboard\app.py

# MQTT subscriber (another terminal)
python src\subscriber.py            # or: python src\subscriber.py alarm
```

Everything under `data/` is generated output and is not committed.
`results/` holds archived results that are referenced in the write-up.

### Simulation API

```python
import sim, scenarios as scn
r = sim.run(seed=42, scenario=scn.preset("single-link"), method="predictive")
r.alarm_miss_rate, r.total_switches, r.alarm_outcomes()
custom = scn.custom("weaken-all", target=9, start_s=40, end_s=140, multiplier=3.0)
```

`run()` reads no global state, so it can be called repeatedly in one process.

### Common random numbers

Every random draw is keyed by what is happening (message + hop + link +
attempt for data, node + time for probes, node for traffic), not by event
order. The same message on the same link gets the same outcome under both
methods, so between-method differences come from routing decisions only.
`tests/test_crn.py` enforces this.

## File layout

```
src/
  config.py                  constants
  network.py                 node placement with deterministic rejection sampling
  dodag.py                   initial DODAG via Dijkstra
  routing.py                 base Router (dynamic MRHOF)
  routing_predictive.py      PredictiveRouter with slope + urgency (the proposed method)
  routing_baselines.py       B2 tuned MRHOF, B3 reactive threshold, B4 ETX-trend trigger
  routing_reliability.py     EXPLORATORY max delivery-probability router (not a contribution)
  tune_mrhof.py              bounded MRHOF threshold sweep on development seeds
  confirm.py                 locked held-out evaluation (implements docs/evaluation_plan.md)
  probing.py                 shared probing processes
  battery.py                 battery model, dead-sensor handling
  scenarios.py               ScenarioConfig, presets, custom scenarios
  traffic.py                 routine + alarm generation, flood model
  sensor_state.py            water level -> NORMAL/WARNING/DANGER
  crn.py                     common-random-number link sampler
  sim.py                     run() -> RunResult, CLI, MQTT publisher
  stats_utils.py             t critical values, paired t, exact McNemar
  logging_utils.py           CSV headers and writers
  experiments.py             multi-seed paired batch
  event_metric.py            fixed-cohort event-window analyser
  controlled_mechanism_test.py  4-node mechanism verification
  persistence_ablation.py    isolates slope vs urgency contribution
  diagnose_forecast.py       forecast skill vs persistence
  subscriber.py              MQTT subscriber
  legacy/                    v1 one-off diagnostics (do not run; see its README)
tests/                       pytest suite
dashboard/app.py             Streamlit UI
results/                     archived results (v1 exploratory, figures)
```

## Honest limitations

- Scenarios tested are a specific small set; generalisation to other
  deployment patterns is not established.
- Flood model is a designed joint event; it matches real-world physics
  (a storm causes both effects) but is an explicit modelling assumption.
- The event-window metric was selected after seeing the data, so it's
  exploratory; strict confirmatory evaluation would need fresh seeds.
- Per-seed variance is high in the narrow metric because of small eligible
  alarm counts; a larger experiment or heavier storm would reduce it.
- No fading, mobility, or inter-node interference modelled.

