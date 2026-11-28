# v1 exploratory results (seeds 42-71) — superseded

Produced by the original simulator before the common-random-numbers fix
(commit f7754ef). Kept for the record; **not** the reported outcome.

Why superseded: every link outcome came from one shared RNG stream, so once
the two methods made any different decision, the rest of the run used
different random numbers. Measured on seeds 42-56: ~27% of alarms from
sensors *outside* the affected subtree had different outcomes between methods,
even in the stable scenario. The paired t-test was therefore barely paired.

These seeds were also used to choose the event-window metric, so they are a
development set. Confirmatory numbers come from fresh seeds with frozen code.
