# Legacy scripts (v1 API)

These one-off diagnostics were written against the original simulator API
(module-level `scenarios.SCENARIO`, `config.SEED` mutation, `sim.run(publish_to_mqtt=...)`
writing CSVs into `data/`). They produced the exploratory findings recorded in
`results/v1_exploratory/` and the project history, but they **do not run** against
the refactored `sim.run(seed, scenario, method) -> RunResult` API.

They are kept for traceability only. Do not cite numbers from re-running them.
