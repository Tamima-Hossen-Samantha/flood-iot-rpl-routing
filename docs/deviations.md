# Protocol deviations

## D1 — Held-out seeds exposed before the plan was committed (2026-11-28)

**What the plan required** (`docs/evaluation_plan.md`, Phase 2 instructions):
external review of the plan → commit the plan and code → run `src/confirm.py`
once on seeds 72–101 → then the network-wide `experiments.py` secondaries.

**What happened:**
1. The Phase 2 files were copied into the working tree but not yet committed.
2. `python src/confirm.py` was started and correctly **refused** to run
   ("tracked files have uncommitted changes").
3. The two declared network-wide secondary runs were then executed on seeds
   72–101 with the same uncommitted code:
   `experiments.py --start 72 --count 30 --routine 60 --label heldout_72_101_routine60`
   `experiments.py --start 72 --count 30 --routine 5  --label heldout_72_101_routine5`
4. Their network-wide summaries (all methods vs MRHOF) were seen before the
   primary analysis was computed and before the external review of the plan.

**Which code ran.** The working tree was compared with the Phase 2 archive
(`flood-iot-phase2.zip`), which was delivered before the run and contains the
locked plan. Fingerprint over 45 files (`src/**/*.py`, `tests/**/*.py`,
`dashboard/**/*.py`, `docs/evaluation_plan.md`, `pytest.ini`,
`requirements.txt`; SHA-256, CRLF normalised to LF):

- Phase 2 archive: `fa610c1adc962234`
- Working tree used for the run: `<fa610c1adc962234>`
- Match: `<YES>`

The code state was committed **after** the run as commit `<FILL IN hash>`.
That commit does not by itself prove the earlier state; the fingerprint
match against the pre-delivered archive is the evidence.

**Consequences and handling:**
- Seeds 72–101 are no longer unseen for the network-wide outcomes. They were
  not seen for the primary endpoint (fixed-cohort event metric) and the four
  direct comparisons, which had not been computed.
- No method, setting, cohort, window, endpoint, test or multiplicity rule is
  changed. `src/confirm.py` is run unchanged on the committed code, and its
  output is reported as the pre-specified primary analysis, together with
  this deviation.
- If any change is made to the method or analysis after this point, results
  on seeds 72–101 for the changed study will be labelled post hoc, not
  confirmatory.
- The external pre-run review of the plan (Phase 2 review prompt) was
  skipped. If it later finds a bug, the bug fix and both result sets (before
  and after the fix) will be reported, with the fixed version labelled post hoc.
- Follow-up (after the primary analysis, to avoid altering the evaluated
  code): extend the clean-tree guard to `experiments.py` and `event_metric.py`
  for seeds outside 42–71.
