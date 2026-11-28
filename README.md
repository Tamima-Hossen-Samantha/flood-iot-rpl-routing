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

Requires Python 3.10+, Mosquitto broker on `localhost:1883` for the MQTT path.

```powershell
python -m venv flood-iot
.\flood-iot\Scripts\Activate.ps1
pip install -r requirements.txt

# Single run
python src\sim.py predictive
python src\sim.py mrhof

# Full 240-run paired experiment (~1 min)
python src\experiments.py

# Diagnostics
python src\diagnose_forecast.py
python src\controlled_mechanism_test.py
python src\persistence_ablation.py

# Dashboard
streamlit run dashboard\app.py
```

Outputs land in `data/` for single runs and `data/experiments/` for the
batch runner.

## File layout

```
src/
  config.py                  constants
  network.py                 node placement with deterministic rejection sampling
  dodag.py                   initial DODAG via Dijkstra
  routing.py                 base Router (dynamic MRHOF)
  routing_predictive.py      PredictiveRouter with slope + urgency
  probing.py                 shared probing processes
  battery.py                 battery model, dead-sensor handling
  scenarios.py               degradation schedules
  traffic.py                 routine + alarm generation, flood model
  sensor_state.py            water level → NORMAL/WARNING/DANGER
  sim.py                     orchestrator
  logging_utils.py           CSV message and switch logging
  experiments.py             multi-seed paired batch
  diagnose_*.py              targeted diagnostics
  event_metric.py            fixed-cohort event-window analyser
  controlled_mechanism_test.py  4-node mechanism verification
  persistence_ablation.py    isolates slope vs urgency contribution
dashboard/
  app.py                     Streamlit UI
data/
  single-run message and switch CSVs, experiment summary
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

