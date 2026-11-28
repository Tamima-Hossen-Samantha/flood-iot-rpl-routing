"""Common-random-number guarantees the paired evaluation relies on."""
import pytest

import scenarios as scn
import sim
from crn import LinkSampler


def test_sampler_is_deterministic_and_key_dependent():
    s = LinkSampler(42)
    assert s.attempts(2.0, 4, "data", "m1", 0, 1, 2) == s.attempts(2.0, 4, "data", "m1", 0, 1, 2)
    outcomes = {s.attempts(2.0, 4, "data", f"m{i}", 0, 1, 2) for i in range(50)}
    assert len(outcomes) > 1


def test_same_inputs_same_result():
    a = sim.run(seed=45, scenario=scn.preset("single-link"), method="predictive")
    b = sim.run(seed=45, scenario=scn.preset("single-link"), method="predictive")
    assert a.messages == b.messages
    assert a.switch_events == b.switch_events


@pytest.mark.parametrize("name", scn.PRESETS)
def test_alarm_schedule_identical_across_methods(name):
    a = sim.run(seed=43, scenario=scn.preset(name), method="mrhof")
    b = sim.run(seed=43, scenario=scn.preset(name), method="predictive")
    assert a.alarm_outcomes().keys() == b.alarm_outcomes().keys()
    assert a.stats["alarms_generated"] == b.stats["alarms_generated"]
    assert a.stats["routine_generated"] == b.stats["routine_generated"]


def test_same_path_implies_same_outcome():
    """If an alarm took the same route in both methods, it must have the
    same fate: link draws depend on (message, hop, link), not event order."""
    a = sim.run(seed=44, scenario=scn.preset("stable"), method="mrhof")
    b = sim.run(seed=44, scenario=scn.preset("stable"), method="predictive")
    pa = {(r[1], r[3]): (r[7], r[9]) for r in a.messages if r[2] == "alarm"}
    pb = {(r[1], r[3]): (r[7], r[9]) for r in b.messages if r[2] == "alarm"}
    same_path = [k for k in pa if pa[k][1] == pb[k][1]]
    assert len(same_path) > 0.5 * len(pa)
    for k in same_path:
        assert pa[k][0] == pb[k][0], k
