# Flood-IoT: Predictive Routing for Flood-Monitoring Networks

**Cost-Aware Predictive Parent Switching for Reliable MQTT Alarm Delivery in RPL-Based IoT Networks**

A Python research and teaching prototype that simulates a flood-monitoring sensor network, compares routing strategies, and connects gateway deliveries to a real MQTT broker.

Developed as an undergraduate CSE IoT course project at the **University of Liberal Arts Bangladesh (ULAB)**.

> **Project scope:** Wireless communication, sensors, water levels, routing and energy consumption are simulated. MQTT publishing and subscribing use a real Mosquitto broker. Alarm deadlines are evaluated at the simulated gateway.

## Overview

Flood-monitoring sensors may need several forwarding steps to reach a gateway. When a connection deteriorates, choosing when to change the next forwarding sensor becomes important.

This project investigates a parent-switching rule that combines:

1. A short-term forecast of link deterioration.
2. An estimated benefit-versus-cost calculation.
3. Additional urgency from water-level state and queued alarms.

The proposed method is compared with default MRHOF, tuned MRHOF, a reactive rule and a trend trigger. An additional reliability-oriented router is included for exploration.

The repository provides:

- A reproducible SimPy simulation.
- A simplified RPL-style DODAG and dynamic parent selection.
- Controlled degradation and sensor-failure scenarios.
- Paired experiments using common random numbers.
- Statistical analysis across deployments.
- A Streamlit dashboard with configurable sensor events.
- Real MQTT publication and subscriber-backed live monitoring.


## Demonstration

![Flood-IoT dashboard showing the sensor network and event controls](docs/images/dashboard.png)

**[Watch the project demonstration](YOUR_VIDEO_URL)**

The demonstration shows scenario configuration, parent-route changes,
alarm delivery results, and real MQTT messages received through Mosquitto.

## Screenshots

<details>
<summary>Routing comparison results</summary>

![Alarm delivery and parent-switching results for one deployment](docs/demo/image)

Results from one deployment illustrate system behaviour.
The multi-deployment evaluation and its uncertainty are reported below.

</details>

Gateway deliveries are published as JSON messages and received by
a subscriber. The displayed latency and deadline status come from
the simulated sensor-to-gateway journey.

</details>

## System architecture

```text
Simulated water sensors
        |
        | Routine readings and alarms
        v
Simulated queues and multi-hop forwarding
        |
        | Parent selection, retries and link estimation
        v
Simulated gateway
        |
        | Optional real MQTT publication
        v
Mosquitto broker
        |
        v
Dashboard subscriber / command-line subscriber
```

The two parts serve different purposes:

- **Simulation:** evaluates routing behaviour, delivery and modelled costs.
- **MQTT integration:** demonstrates gateway-to-application communication.

## Main features

### Network and routing

- 30 sensors and one gateway.
- Distance-based radio connectivity.
- Deterministic rejection sampling for connected deployments.
- Initial minimum-total-ETX routes built using Dijkstra.
- Dynamic parent selection.
- EWMA link-quality estimation.
- Non-parent probing and recovery probing.
- Parent-chain checks and a forwarding hop limit.

### Traffic and failures

- Routine readings and deadline-constrained alarms.
- FIFO forwarding queues.
- Up to four transmission attempts per hop.
- Gradual degradation of a selected link.
- Gradual degradation of all outgoing links from a selected sensor.
- Scheduled sensor failure.
- A modelled rising-water event with elevated alarm probability.
- Accounting for alarms that a dead source could not send.

### Interactive dashboard

- Select any sensor.
- Add, remove or combine scheduled events.
- Compare routing methods.
- View completed-run metrics.
- Replay recorded parent changes over time.
- Rerun the previous configuration and compare fingerprints.
- Receive gateway messages through a real MQTT subscriber.
- Display saved evaluation results.
- Download the displayed results table.

## Requirements

- Python and `pip`.
- Dependencies listed in `requirements.txt`.
- Mosquitto for the real MQTT demonstration.
- A browser for the Streamlit dashboard.

The original development setup used Windows 11 and Python 3.14. The reviewed source snapshot's automated tests also passed in a Python 3.12 environment.

No physical sensors or microcontrollers are required.

## Installation

Download or clone the repository, then open PowerShell in its root directory.

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, allow locally permitted scripts for the current process:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

Install the Python dependencies:

```powershell
python -m pip install -r requirements.txt
```

For development and automated checks, install pytest if it is not already available:

```powershell
python -m pip install pytest
```

Install Mosquitto from:

https://mosquitto.org/download/

The ordinary routing simulation can run without a broker. Real MQTT publishing requires one.

## Quick start

Start the dashboard from the repository root:

```powershell
python -m streamlit run dashboard\app.py
```

Open:

```text
http://localhost:8501
```

For an initial comparison:

1. Select seed `42`.
2. Select a `60 s` routine interval.
3. Keep alarm rate at `1×` and deadline at `2 s`.
4. Select `MRHOF` and `Predictive`.
5. Load a scenario preset or add an event.
6. Click **Run**.
7. Inspect **Results** and **Routing over time**.

Selecting a sensor does not automatically change an existing event. Use **Add event** or load the appropriate preset.

## Running a simulation from the terminal

Run the proposed method:

```powershell
python src\sim.py predictive single-link --seed 42 --routine 60 --save
```

Run default MRHOF:

```powershell
python src\sim.py mrhof single-link --seed 42 --routine 60 --save
```

Other examples:

```powershell
python src\sim.py reactive all-links --seed 42 --routine 60 --save
python src\sim.py trend stable --seed 42 --routine 5 --save
```

Available method names:

```text
mrhof
mrhof_tuned
predictive
reactive
trend
reliability
```

Available scenario presets:

```text
stable
single-link
all-links
sensor-death
```

Use `--help` to inspect the current command-line interface:

```powershell
python src\sim.py --help
```

## Real MQTT demonstration

### 1. Start the broker

If Mosquitto is already running, use the existing broker.

Otherwise, open another PowerShell window:

```powershell
& "C:\Program Files\mosquitto\mosquitto.exe" -v
```

The default project configuration uses:

```text
Host: localhost
Port: 1883
```

### 2. Start a subscriber

To view formatted project messages:

```powershell
python src\subscriber.py
```

To view alarms only:

```powershell
python src\subscriber.py alarm
```

Alternatively, use Mosquitto's independent subscriber to inspect topics and raw JSON:

```powershell
& "C:\Program Files\mosquitto\mosquitto_sub.exe" -h localhost -p 1883 -t "flood/#" -v
```

Start the subscriber before starting the live run.

### 3. Publish gateway deliveries

In the dashboard:

1. Open **Live MQTT**.
2. Click **Start live run**.
3. Confirm the source reports **MQTT broker localhost:1883**.
4. Observe the received messages in the dashboard and subscriber terminal.

For command-line publication:

```powershell
python src\sim.py predictive single-link --seed 42 --routine 60 --mqtt --save
```

Topic structure:

```text
flood/<run_id>/<method>/sensor<id>/<routine|alarm>
```

Example topic:

```text
flood/72e2de8d/predictive/sensor26/alarm
```

Payloads contain information such as:

- Run and method identifiers.
- Original sensor ID.
- Message type.
- Water level.
- Simulated gateway delivery status.
- Simulated latency.
- Hop count and path.

MQTT publication uses QoS 1. It does not recover messages lost before gateway arrival or guarantee the simulated two-second deadline.

### Optional: capture received JSON

From the repository root:

```powershell
& "C:\Program Files\mosquitto\mosquitto_sub.exe" -h localhost -p 1883 -t "flood/#" |
    Tee-Object -FilePath .\mqtt_live.jsonl
```

This displays messages and saves one JSON payload per line.

Press `Ctrl+C` to stop the subscriber.

## Simulation model

### Default settings

| Parameter | Value |
|---|---:|
| Sensors | 30 |
| Gateway ID | 0 |
| Radio range | 60 m |
| Nominal deployment area | 200 × 200 m |
| Traffic generation duration | 300 s |
| Drain period | 5 s |
| Primary routine interval | 60 s |
| High-load routine interval | 5 s |
| Normal alarm probability | 0.01 per sensor per second |
| Alarm deadline | 2 s |
| Maximum attempts per hop | 4 total attempts |
| Routing evaluation interval | 10 s |
| Regular probe interval | 15 s |
| Recovery probe interval | 30 s |
| EWMA coefficient | 0.3 |
| Initial sensor energy | 5,000 model units |
| Modelled DIOs per switch | 3 |

The far-sensor placement permits some coordinates beyond the nominal deployment boundary.

### Link model

Initial distance-based ETX:

```text
ETX(d) = 1 + 2 × (d / radio_range)²
```

Per-attempt success probability:

```text
p = 1 / ETX
```

With four independent attempts:

```text
Hop delivery probability = 1 − (1 − 1/ETX)⁴
```

A connected route can still lose messages because failures compound across hops.

Measured ETX is updated using EWMA. Successful transmissions contribute their attempt count; a completely failed transmission contributes a heuristic penalty of 6.

### Traffic model

Each healthy sensor generates routine readings at the selected interval.

Alarms use a stochastic schedule. They are not implemented as a strict event for every water-threshold crossing.

The flood model raises the target's water level and alarm probability. Water state is also used by the proposed routing decision.

Dead-source scheduled alarms are logged as `suppressed`, preserving comparable offered traffic between methods.

### Energy model

Energy is expressed in model cost units.

The model charges for:

- Data transmission attempts.
- Probe transmission attempts.
- Fixed DIO overhead per parent switch.

Reception and idle listening are not charged. These units are not calibrated joules or a hardware battery-lifetime estimate.

## Routing methods

| Method | Rule |
|---|---|
| MRHOF | Switch when measured path-cost improvement is at least 1.5 ETX |
| Tuned MRHOF | Same rule with threshold 0.5, selected on development seeds |
| Predictive | MRHOF branch plus forecast-based, urgency-weighted net benefit |
| Reactive | Current estimated hop loss exceeds 20%, a cheaper candidate exists, and its 30 s dwell condition is satisfied |
| Trend | Mature current-link slope exceeds 0.02 ETX/s and a cheaper candidate exists; otherwise MRHOF |
| Reliability | Exploratory path metric based on delivery probability |

The reactive and trend comparators are simplified mechanisms for this test bench. The trend comparator is RL-Probe-style, not a full reproduction of the published protocol.

### Proposed predictive method

The router:

1. Maintains timestamped EWMA ETX observations.
2. Estimates a least-squares linear slope using a recent 45 s history window.
3. Forecasts ETX 30 s ahead.
4. Falls back to the current estimate for immature histories.
5. Clips forecasts to `[1, 2 × current ETX]`.
6. Combines forecast loss reduction, urgency and a switching penalty.

History maturity requires at least three samples spanning at least 20 s.

Urgency values:

| State | Model condition | Urgency |
|---|---|---:|
| NORMAL | Water below 2 m | 0 |
| WARNING | Water from 2 m to below 3 m | 0.5 |
| DANGER | Water at least 3 m | 0.9 |

A waiting alarm also raises urgency to 0.9.

These water thresholds are simulation choices, not universal flood-warning thresholds.

For predicted link ETX `e`:

```text
L(e) = (1 − 1/e)⁴

B = max(0, L_current − L_candidate)
    × 0.2 × (1 + urgency) × 30

C = max(0.1, 3 × 0.5 × (1 − urgency))

Predictive signal: B − C > 1.0
```

The router switches on the measured MRHOF signal or the predictive signal.

The benefit is based on first-hop loss. The decision penalty is a model weight rather than a physical energy conversion. Higher urgency reduces this penalty without reducing the actual energy charged for a switch.

## Scenarios

| Preset | Behaviour |
|---|---|
| `stable` | No imposed degradation |
| `single-link` | Target → initial-parent link ramps from 1× to 4× ETX during 60–180 s |
| `all-links` | All target outgoing links receive the same ramp |
| `sensor-death` | Target fails at 150 s |

The default target is sensor 17.

Weakening persists at its final multiplier after the ramp. In the single-link case, the affected edge remains the edge to the initial parent.

The weakening presets also enable a target flood event:

- Starts at 20 s.
- Water rises from 1.0 m towards 3.5 m over 100 s, with noise.
- Alarm probability is multiplied by four during `[20, 180)` s.

Custom dashboard events can use other targets, times and multipliers.

## Dashboard guide

| Tab | Purpose |
|---|---|
| Scenario | Select sensors and configure scheduled events |
| Results | Compare completed-run metrics |
| Routing over time | Reconstruct routes from recorded switch events |
| Live MQTT | Receive gateway publications at a watchable simulation speed |
| Evaluation | Display saved evaluation CSVs |

### Behaviour to know

- **Run** executes the configured comparison and opens Results.
- **Replay** reruns the previous configuration without the result cache and compares fingerprints.
- The time slider is recorded-run playback.
- The first event defines the dashboard's affected-cohort metric when multiple events are combined.
- Events are fixed when a live run starts; editing the scenario does not inject events into an active run.
- The Live MQTT implementation currently uses the default alarm multiplier and deadline: `1×` and `2 s`.
- If the broker is unavailable, the live feed can fall back to local delivery. A local fallback is not evidence of MQTT reception.
- The Evaluation tab requires saved result files; it does not launch a batch experiment.

## Metrics

| Metric | Definition |
|---|---|
| Alarm miss rate | `(late + lost) / generated alarms` |
| Offered-alarm miss rate | `(late + lost + suppressed) / (generated + suppressed)` |
| Routine delivery ratio | `delivered routine / generated routine` |
| Parent switches | Number of accepted parent changes |
| Control overhead | Modelled DIO overhead and probe counts |
| Energy used | Total model cost across sensors |
| Operational sensors | Sensors remaining operational at the end |

An alarm is on time if simulated generation-to-gateway delay is at most 2 s.

A lost alarm is a deadline miss even when no late arrivals are recorded.

The subscriber only observes received publications. It cannot independently infer the number of lost or suppressed sensor messages.

## Evaluation design

Development deployments use seeds `42–71`. Evaluation deployments use seeds `72–101`.

Methods are paired by deployment and scheduled alarm identities. Keyed common random numbers reduce unrelated random-stream drift.

The primary endpoint uses:

- `single-link` scenario.
- 60 s routine reporting.
- Sensor 17 and its descendants in the initial DODAG.
- Alarms generated during `[20, 180)` s.
- Late, lost and suppressed alarms counted as misses.
- Per-seed paired differences.
- Two-sided paired t-tests.
- Holm correction across four comparisons.

Each eligible deployment receives equal weight. A seed without eligible alarms has an undefined event rate and is excluded and reported.

See:

- [Evaluation plan](docs/evaluation_plan.md)
- [Deviation record](docs/deviations.md)

The deviation record matters when interpreting the evaluation chronology; the dashboard's “held-out” label alone does not establish that all intended locking steps preceded inspection of results.

## Reported primary results

The displayed evaluation produced the following primary comparisons across 30 evaluation deployments.

Difference is **predictive minus baseline**. Negative values favour predictive.

| Baseline | Baseline miss % | Predictive miss % | Difference, pp | 95% CI, pp | Holm-adjusted p | Significant |
|---|---:|---:|---:|---|---:|---|
| MRHOF | 29.635 | 27.702 | −1.933 | −8.83 to +4.96 | 1.000 | No |
| Tuned MRHOF | 24.394 | 27.702 | +3.308 | −4.82 to +11.43 | 1.000 | No |
| Reactive | 26.164 | 27.702 | +1.538 | −3.19 to +6.26 | 1.000 | No |
| Trend | 26.027 | 27.702 | +1.675 | −3.54 to +6.89 | 1.000 | No |

Mean parent switches per run:

| Method | Switches |
|---|---:|
| MRHOF | 28.9 |
| Tuned MRHOF | 83.8 |
| Predictive | 36.2 |
| Reactive | 16.2 |
| Trend | 31.5 |

### Interpretation

The proposed method had a lower observed average miss rate than default MRHOF, but the experiment did not establish a statistically significant primary advantage.

It also did not establish superiority over tuned MRHOF, reactive or trend.

These results do not prove equivalence. They show that the tested configuration does not provide sufficient evidence for a consistent advantage.

Single-run demonstrations and secondary analyses should be interpreted separately from this primary result.

## Controlled mechanism demonstration

A separate two-route example isolates a deteriorating current link and a stable alternative.

Run:

```powershell
python src\controlled_mechanism_test.py
python src\persistence_ablation.py
```

Reported first-switch times:

| Configuration | First switch |
|---|---:|
| MRHOF | 180 s |
| Same predictive policy with persistence instead of slope | 140 s |
| Full slope-based predictive policy | 110 s |

On this controlled trace:

- The full policy switches 70 s before MRHOF.
- Slope forecasting contributes 30 s beyond the same policy without slope.

This is a synthetic mechanism illustration, not a generalisation across deployments.

The script's `+0.58` expected-delivery calculation uses selected first-hop probabilities. It is not a measured end-to-end or MQTT deadline improvement.

## Reproducing experiments

Run the automated tests:

```powershell
python -m pytest -q
```

The reviewed source snapshot passed **137 tests**.

Run a development batch:

```powershell
python src\experiments.py --start 42 --count 30 --routine 60 --label dev_routine60
```

For the five-second operating point:

```powershell
python src\experiments.py --start 42 --count 30 --routine 5 --label dev_routine5
```

With six methods, four scenarios and 30 seeds, one such batch contains 720 runs.

Run the declared pipeline on development seeds:

```powershell
python src\confirm.py --dry-run
```

The confirmation runner without `--dry-run` targets the declared evaluation seeds and requires clean tracked files:

```powershell
python src\confirm.py
```

Use the documented code revision, settings and deviation record when reproducing reported results. Changes made after evaluation belong to a separately identified experiment.

## Outputs

With `--save`, a simulation writes message and switch logs, plus decision logs when available.

Example names:

```text
data/single-link_predictive_seed42_messages.csv
data/single-link_predictive_seed42_switches.csv
data/single-link_predictive_seed42_predictive_decisions.csv
```

Batch runs write to their labelled experiment directory.

The confirmation pipeline produces:

```text
confirmatory.csv
secondary.csv
manifest.json
```

The manifest records the code revision, settings and deployment fingerprints.

The dashboard searches for confirmation results under:

```text
results/confirm_heldout_72_101/
```

or:

```text
data/experiments/confirm_heldout_72_101/
```

Generated outputs may be excluded from version control. Source-only downloads will therefore not necessarily contain populated Evaluation tables.

## Repository structure

```text
.
├── dashboard/
│   └── app.py                     # Streamlit interface
├── docs/
│   ├── evaluation_plan.md         # Declared evaluation specification
│   └── deviations.md             # Evaluation deviations
├── src/
│   ├── config.py                  # Shared configuration
│   ├── network.py                 # Connected deployment generation
│   ├── dodag.py                   # Initial ETX-based routes
│   ├── routing.py                 # Shared router and MRHOF
│   ├── routing_predictive.py      # Proposed switching policy
│   ├── routing_baselines.py       # Tuned, reactive and trend comparators
│   ├── routing_reliability.py     # Exploratory reliability metric
│   ├── traffic.py                 # Generation, queues and forwarding
│   ├── scenarios.py               # Scheduled events and flood model
│   ├── probing.py                 # Candidate and recovery probes
│   ├── battery.py                 # Model energy accounting
│   ├── sensor_state.py            # Water-state classification
│   ├── crn.py                     # Keyed random sampling
│   ├── logging_utils.py           # Event logging
│   ├── sim.py                     # Simulation API and CLI
│   ├── live_feed.py               # Live simulation and MQTT feed
│   ├── subscriber.py              # Command-line MQTT subscriber
│   ├── experiments.py             # Batch experiments
│   ├── event_metric.py            # Fixed-cohort event analysis
│   ├── stats_utils.py             # Statistical helpers
│   ├── confirm.py                 # Declared evaluation pipeline
│   ├── controlled_mechanism_test.py
│   └── persistence_ablation.py
├── tests/
├── requirements.txt
└── README.md
```

Historical scripts and dashboard backups, where present, are not the main application entry points.

## Limitations

- Simplified RPL-style routing rather than a complete standards-conformant stack.
- No full Trickle implementation or realistic control-message propagation.
- No detailed interference, collision, channel or radio propagation model.
- No real TCP-over-lossy-wireless behaviour.
- Modelled delays rather than hardware measurements.
- Control overhead consumes model energy but does not model switching airtime or settling disruption.
- Reception and idle listening energy are omitted.
- Predictive benefit considers first-hop loss.
- The fixed traffic weight does not equal the actual 60 s reporting rate.
- The maturity guard checks the current link, despite a comment describing symmetric checking.
- No predictive dwell-time or two-consecutive-check gate.
- Alarms are stochastically scheduled rather than generated strictly by threshold crossings.
- Most observed deadline failures are losses; late arrivals are uncommon.
- Evaluation uses a fixed target sensor, 30 sensors and short runs.
- Connected layouts may still offer poor alternative parents.
- The model and method have not been validated on deployed hardware.

## Future work

- Evaluate an end-to-end delivery benefit rather than first-hop loss alone.
- Account for forecast uncertainty and candidate-history quality.
- Model radio contention, control airtime and switching disruption.
- Broaden targets, deployments and traffic conditions.
- Validate key experiments in Contiki-NG/Cooja or on hardware.
- Investigate when a simpler reactive policy provides a better trade-off.

## References and background

- [RFC 6550: RPL](https://www.rfc-editor.org/rfc/rfc6550)
- [RFC 6719: MRHOF](https://www.rfc-editor.org/rfc/rfc6719)
- [SimPy](https://simpy.readthedocs.io/)
- [Eclipse Mosquitto](https://mosquitto.org/)
- [Eclipse Paho MQTT Python](https://eclipse.dev/paho/files/paho.mqtt.python/html/)
- [Streamlit](https://docs.streamlit.io/)

The project investigates a combination of mechanisms; it does not claim that link prediction, urgency-aware routing or delivery-probability metrics are individually new.