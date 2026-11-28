# Locked evaluation plan (held-out seeds 72–101)

Status: **LOCKED** once this file is committed. The commit that adds it is the
code revision for the held-out run. `src/confirm.py` records the commit hash in
`manifest.json` and refuses to run on held-out seeds if tracked files are modified.

Written 2026-11-28, after the development work on seeds 42–71 described in §9,
and **before any simulation was run on seeds 72–101**.

## 1. Questions under test

The plan fixes the analysis, not the conclusion. The held-out results might
favour the predictive method, a simpler baseline, or neither.

- **Q1.** Does the predictive method miss fewer flood-window alarms in the affected
  cohort than default MRHOF (hysteresis 1.5)? This is the proposal's H1.
- **Q2.** …than MRHOF with a threshold tuned on development seeds?
- **Q3.** …than the reactive loss-threshold rule (B3)?
- **Q4.** …than the ETX-trend trigger (B4)?

Q1–Q4 form one confirmatory family. A non-significant difference is **not**
evidence of equivalence and will not be described as such.

## 2. Primary endpoint

| Item | Definition |
|---|---|
| Scenario | `single-link`: target sensor 17's link to its **initial** parent ramps linearly 1× → 4× ETX over t = 60–180 s, then holds; flood model active at the target (water 1.0 → 3.5 m from t = 20 s over 100 s; alarm rate ×4 during t = 20–180 s). |
| Report interval | Routine reading every **60 s** per sensor (the original design's one-minute reporting). |
| Population (cohort) | Target sensor 17 **plus all its descendants in the initial DODAG**. The initial DODAG is the same for every method on a seed, so the cohort is fixed before methods diverge. |
| Time window | Alarms generated in **[20, 180) s**: from water-rise onset to the end of degradation. |
| Alarm matching | By identity (sensor id, generation time). Common random numbers guarantee every method has the same scheduled alarms. |
| Miss | Status ≠ on time: **late (> 2 s), lost, or suppressed** (the sensor was dead when the alarm was scheduled). |
| Per-seed rate | misses / eligible alarms. A seed with zero eligible alarms has an undefined rate and is excluded from that comparison (counted and reported). |
| Statistic | Per-seed paired difference, predictive − baseline. Mean and 95% Student-t CI. Two-sided paired t test, df = n − 1. Each deployment weighs equally. |
| Multiplicity | **Holm–Bonferroni over Q1–Q4**, family-wise α = 0.05. A comparison is called significant only if its Holm-adjusted p < 0.05. |

Reported for every comparison: both arms' mean miss rates, the difference, its
95% CI, raw and Holm p, per-seed win/tie/loss counts, mean parent switches per
run, and mean modelled energy per run.

## 3. Methods and frozen settings

All methods share the same EWMA ETX estimator (α = 0.3), probing (one random
non-parent neighbour every 15 s, recovery probes every 30 s), 10 s evaluation
timer, rank-based loop avoidance, up to 4 MAC attempts per hop, local
unreachability after 3 consecutive failures, traffic, flood model and failure
handling.

| Name | Role | Settings |
|---|---|---|
| `mrhof` | B1 baseline | Hysteresis 1.5 (default). |
| `mrhof_tuned` | B2 baseline | Hysteresis **0.5**, chosen by `src/tune_mrhof.py` on dev seeds from the grid {0.5, 1.0, 1.5} using the primary development metric (ties → fewer switches). Dev results: 0.5 → 31.52%, 1.0 → 32.60%, 1.5 → 35.74% mean miss. 0.5 is the edge of the grid; lower values were not tried. |
| `predictive` | Proposed method, **unchanged since v1** | Horizon 30 s; slope window 45 s; ≥ 3 samples spanning ≥ 20 s; forecast capped at 2× current; benefit threshold 1.0; `TRAFFIC_RATE_PER_S` 0.2; overhead weight 0.5; urgency NORMAL/WARNING/DANGER = 0/0.5/0.9; also switches on MRHOF hysteresis 1.5. |
| `reactive` | B3 baseline | Switch when the current link's per-hop loss (1 − 1/ETX)^4 > 0.20 and ≥ 30 s since the last switch, to the cheapest measured candidate. |
| `trend` | B4 baseline | If the current parent's 45 s least-squares ETX slope > 0.02 ETX/s (mature history), switch to the cheapest cheaper candidate; otherwise MRHOF (1.5). No RSSI in this simulator. |
| `reliability` | **Exploratory only**, not a contribution | Path metric Σ −log q(ETX), q = 1 − (1 − 1/ETX)^4; hysteresis 0.05; on-node information model in `src/routing_reliability.py`. |

Known property of the unchanged predictive method, stated in advance:
`TRAFFIC_RATE_PER_S` = 0.2 matched the old 5 s reporting. At 60 s reporting it no
longer equals the real message rate and acts as a fixed weight on expected loss.
It was deliberately **not** changed after seeing results.

## 4. Seeds, topology and code

- Held-out seeds: **72, 73, …, 101** (30 seeds). Never simulated before this plan was committed.
- Topology: `network.make_network(n_random=25, n_far=5, seed)`, 200 × 200 m, 60 m
  radio range, gateway at (0, 0). A candidate layout is redrawn with a derived
  RNG offset until gateway-connected (≤ 100 attempts). Accepted layout
  fingerprints (`topology_hash`) are written to `manifest.json`.
- Target sensor 17 for every seed. This is not topology-conditioned; in some
  layouts it has few or no lower-rank alternatives. Disclosed limitation.
- Code revision: the commit containing this file. Recorded automatically.
- Simulation: 300 s of traffic + 5 s drain; common random numbers (`src/crn.py`).

## 5. Suppressed alarms and battery deaths

- The alarm schedule is drawn every second per sensor, independent of node
  health, so all methods share it.
- An alarm scheduled while its sensor is dead (battery or scenario) is logged
  as `suppressed` and **counts as a miss** in the primary endpoint.
- Reported for every method: alarms and routine readings suppressed,
  operational sensors at the end, energy used, parent switches, probes.
- A method that delivers a higher fraction while losing sensor service is
  reported as a trade-off, not an improvement.

## 6. Secondary analyses (declared; descriptive, no multiplicity claim)

Produced by `src/confirm.py` (`secondary.csv`):
1. Q1–Q4 with population = target sensor 17 only.
2. Q1–Q4 in the `all-links` scenario (all of sensor 17's outgoing links degrade).
3. Predictive vs `mrhof` and `mrhof_tuned` at 5 s reporting (higher load).
4. Pooled-alarm difference with a 95% paired seed-cluster bootstrap CI (5000
   draws, RNG seed 20261128) for every comparison.
5. Exploratory: `reliability` vs `mrhof` and vs `predictive`, single-link and
   all-links, with switching and energy cost.

Produced by `src/experiments.py` (network-wide, all 4 scenarios, all methods):

```
python src/experiments.py --start 72 --count 30 --routine 60 --label heldout_72_101_routine60
python src/experiments.py --start 72 --count 30 --routine 5  --label heldout_72_101_routine5
```

Supplementary: exact McNemar per comparison (ignores clustering; descriptive).

## 7. What will be reported

All confirmatory and secondary results, whichever direction they point,
including null and unfavourable ones. Development results (§9) are reported
as development results and never pooled with held-out results.

## 8. Not done (disclosed limitations)

- Tuned MRHOF grid limited to three values; the optimum may lie below 0.5.
- Predictive, reactive and trend parameters were set from first principles, not tuned.
- No RSSI, fading, interference or mobility; idealised instant propagation of
  advertised rank/weight within an evaluation round; DIO cost only drains battery.
- Single target sensor; 30 nodes; 300 s runs.
- The controlled mechanism test and persistence ablation use one synthetic
  trace and analytic expected deliveries; they illustrate the mechanism and
  are not part of this evaluation.

## 9. Development results seen before locking (seeds 42–71)

Dry run of `src/confirm.py --dry-run`, primary endpoint:

| Predictive vs | Diff (pp) | 95% CI | p raw | p Holm |
|---|---|---|---|---|
| mrhof (1.5) | −6.77 | [−12.28, −1.25] | 0.018 | 0.072 |
| mrhof_tuned (0.5) | −2.55 | [−8.48, +3.38] | 0.387 | 1.000 |
| reactive | +1.35 | [−5.10, +7.80] | 0.672 | 1.000 |
| trend | +0.30 | [−3.19, +3.80] | 0.860 | 1.000 |

Mean parent switches per run (single-link, 60 s): mrhof 26, mrhof_tuned 80,
predictive 32, reactive 16, trend 32, reliability 77.

These seeds were used to select the 60 s operating point (justified by the
original one-minute design, but adopted after seeing development results), the
event metric, and the tuned MRHOF threshold. They are a development set.
