# Review request: Phase 2 of the Flood-IoT RPL routing project (pre-registration review)

You are reviewing code and a locked evaluation plan **before** the held-out run.
Be adversarial. Find bugs, unfair comparisons, and anything in the plan that is
ambiguous enough to allow a choice after seeing results. Give file:line and a
concrete failure scenario. No praise.

The held-out seeds 72–101 have **not** been simulated. Do not suggest running them
as part of the review. Anything you find must be fixed before they are run.

## Context

Course project (ULAB CSE): "Cost-Aware Predictive Parent Switching for Reliable
MQTT Alarm Delivery in RPL-Based IoT Networks." SimPy simulation: 30 sensors + 1
gateway, 200×200 m, 60 m range, ETX(d) = 1 + 2(d/60)², per-attempt success 1/ETX,
up to 4 attempts per hop. Phase 1 (already reviewed) added common random numbers
(all draws keyed by message/hop/link/attempt or node/time), a pure
`sim.run(seed, scenario, method, ...) -> RunResult` API, and tests.

Read `docs/evaluation_plan.md` first. It is the pre-registration.

## How we got here (development seeds 42–71 only)

1. With 5 s routine reporting, predictive vs MRHOF showed no effect on the event metric.
2. Diagnostic oracles: a true-current-ETX MRHOF did not help. A perfect-forecast
   version of the predictive policy added little over the real forecast. A
   max-delivery-probability router (Σ −log q(ETX)) using true ETX removed
   18–25 pp of misses, which points to an objective mismatch
   (min total ETX ≠ max delivery under capped retries).
3. The original proposal specifies one reading per minute. At 60 s the
   predictive method, unchanged, gave −6.8 pp vs MRHOF on the event metric.
4. Adding the proposal's baselines showed the reactive rule (B3) and the trend
   trigger (B4) match or beat that gain. So a bounded tuned-MRHOF comparator (B2)
   was added: grid {0.5, 1.0, 1.5}, dev seeds only, selected 0.5 (edge of grid).
5. Dev dry run of the locked pipeline: predictive vs mrhof −6.77 pp (raw p 0.018,
   Holm 0.072); vs mrhof_tuned −2.55; vs reactive +1.35; vs trend +0.30. None
   significant after Holm.

## What Phase 2 changed

- `src/config.py`: `ROUTINE_INTERVAL_S` = 60 (was 5); `ROUTINE_INTERVAL_HIGH_LOAD_S` = 5.
- `src/traffic.py`: `routine_interval_s` parameter. While a sensor is dead, its
  scheduled routine readings and alarms are counted (`routine_suppressed`,
  `alarms_suppressed`) and suppressed alarms are logged with status
  `suppressed`, so every scheduled alarm has one outcome row in every method's run.
- `src/routing.py`: MRHOF threshold is now a class attribute `hysteresis`
  (default `config.HYSTERESIS` = 1.5). `PredictiveRouter` still reads
  `config.HYSTERESIS` directly; its decision code is unchanged since v1.
- `src/routing_baselines.py`: `ReactiveRouter` (B3), `TrendRouter` (B4, subclasses
  PredictiveRouter only to reuse the ETX history; `choose_parent` fully
  overridden), `TunedMRHOF` (B2, hysteresis 0.5), `mrhof_with_threshold()`.
- `src/routing_reliability.py`: exploratory `ReliabilityRouter`; overrides
  `mrhof_process` and keeps `adv_weight` per node; documented information model.
- `src/sim.py`: method registry (mrhof, mrhof_tuned, predictive, reactive, trend,
  reliability); `RunResult.offered_alarm_miss_rate`, `energy_used`,
  `operational_sensors`, `topology_hash`; `--routine`.
- `src/event_metric.py`: any method vs any baseline; cohort `subtree` (primary) or
  `target`; per-seed paired t (primary), pooled + paired seed-cluster bootstrap,
  McNemar; optional result cache keyed by (scenario, method, seed, routine, target).
- `src/stats_utils.py`: Student-t two-sided p via regularised incomplete beta; Holm.
- `src/tune_mrhof.py`: the bounded sweep; refuses any argument.
- `src/confirm.py`: runs the locked plan; `--dry-run` uses dev seeds; the held-out
  mode refuses to start if tracked files are modified; writes `confirmatory.csv`,
  `secondary.csv`, `manifest.json` (seeds, topology hashes, frozen settings, git
  commit) and per-seed CSVs.
- `tests/test_methods.py`: every method runs at 60 s and 5 s, stays loop-free and
  keeps the alarm schedule; offered-load count; suppression accounting; tuned
  value frozen and in grid; t p-value, Holm and McNemar values; tune script
  refuses arguments. 133 tests pass.

## What to check (priority order)

1. **Plan ambiguity.** Can any reported number be chosen after seeing results?
   Check: endpoint, cohort, window, miss definition, handling of zero-alarm seeds,
   the Holm family, and which outputs are confirmatory vs secondary. Is anything in
   `confirm.py` inconsistent with the plan text?
2. **Fairness of comparators.** Do all methods share the estimator, probing, timer,
   eligibility and failure handling as the plan claims? Does any method get
   information the others lack? Is the trend baseline really "no cost rule"? Is
   the reactive dwell or loss threshold implemented as described?
3. **Tuned MRHOF.** Is the selection procedure in `tune_mrhof.py` exactly the
   primary metric as defined in the plan (same cohort, window, miss definition,
   averaging over seeds with alarms)? Does changing `Router.hysteresis` leak into
   PredictiveRouter, TrendRouter or ReliabilityRouter?
4. **Suppression.** Is a suppressed alarm counted exactly once? Can a method gain
   by killing a sensor (for example, alarms never scheduled)? Is `alarm_outcomes()`
   key equality between methods guaranteed when one method's sensor dies and the
   other's does not?
5. **Statistics.** Check `t_two_sided_p` (incomplete beta), `holm`,
   `cluster_bootstrap` (resampling seeds with replacement, percentile CI indices),
   and `paired_t`. Is the per-seed difference computed on identical denominators?
6. **Cache correctness** in `analyze(..., cache=...)`: can a cached RunResult be
   reused for a different scenario, routine interval or target?
7. **Reliability router.** Is it honestly "on-node" under the documented
   information model, or does it use global information? Loop avoidance correct?
8. **Tests** that pass vacuously or do not test what they claim.

## Known and accepted (do not report as new)

- `TRAFFIC_RATE_PER_S` = 0.2 in the predictive method no longer matches the real
  rate at 60 s; deliberately unchanged and disclosed in the plan.
- The predictive "symmetric maturity guard" only checks the current parent's
  history; first-hop-only benefit term; both disclosed, method unchanged.
- Tuned grid edge at 0.5; target fixed at sensor 17; idealised rank propagation;
  DIO cost only drains battery; ~24% baseline loss.

## Output format

1. Must-fix before the held-out run (file:line, scenario, fix).
2. Plan wording that allows post-hoc choice, with suggested exact replacement text.
3. Fairness or information-leak issues.
4. Statistical problems.
5. Nice-to-have (can wait until after the run).
