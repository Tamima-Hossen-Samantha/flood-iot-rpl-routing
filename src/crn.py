"""Common random numbers (CRN) for paired method comparison.

Problem this solves: the original simulator drew every link outcome from one
shared random.Random stream. The first time two routing methods made a
different decision, every later draw in the whole network shifted, so the
two runs became effectively independent (measured: ~27% of alarms outside
the affected subtree had different outcomes between methods, even in the
stable scenario). The "paired" t-test was therefore barely paired.

Fix: every random draw is keyed by WHAT is happening, not by WHEN it is
reached in the event order. A data transmission of message M on link a->b,
attempt k, gets the same uniform number in both methods. Unaffected links
therefore produce identical outcomes for identical messages, and the
between-method difference reflects routing decisions, not RNG drift.

String seeds to random.Random are hashed with SHA-512 (seed version 2), so
results are stable across processes and independent of PYTHONHASHSEED.
"""

from __future__ import annotations

import random


def keyed_rng(seed: int, *parts) -> random.Random:
    """A fresh Random whose stream depends only on (seed, parts)."""
    key = "|".join(str(p) for p in (seed,) + parts)
    return random.Random(key)


class LinkSampler:
    """Deterministic per-transmission success draws."""

    def __init__(self, seed: int):
        self.seed = seed

    def attempts(self, etx_true: float, max_attempts: int, *key) -> tuple[bool, int]:
        """Simulate up to max_attempts tries; each succeeds with prob 1/etx.
        Returns (succeeded, attempts_used). Same key -> same uniforms."""
        if etx_true < 1.0:
            etx_true = 1.0
        rng = keyed_rng(self.seed, "tx", *key)
        p = 1.0 / etx_true
        for attempt in range(1, max_attempts + 1):
            if rng.random() < p:
                return True, attempt
        return False, max_attempts
