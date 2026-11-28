"""Every registered method runs, stays loop-free, keeps the common traffic
schedule, and the new accounting fields are consistent."""
import sys

import pytest

import scenarios as scn
import sim
from routing_baselines import hop_loss
from routing_reliability import hop_weight


@pytest.mark.parametrize("method", list(sim.METHODS))
@pytest.mark.parametrize("routine", [60.0, 5.0])
def test_runs_loop_free_and_paired(method, routine):
    base = sim.run(seed=46, scenario=scn.preset("single-link"), method="mrhof",
                   routine_interval_s=routine)
    r = sim.run(seed=46, scenario=scn.preset("single-link"), method=method,
                routine_interval_s=routine)
    assert r.broken_chains == []
    assert r.alarm_outcomes().keys() == base.alarm_outcomes().keys()
    s = r.stats
    assert s["alarms_generated"] == s["alarms_on_time"] + s["alarms_late"] + s["alarms_lost"]


def test_routine_interval_controls_offered_load():
    a = sim.run(seed=46, scenario=scn.preset("stable"), method="mrhof", routine_interval_s=60)
    b = sim.run(seed=46, scenario=scn.preset("stable"), method="mrhof", routine_interval_s=5)
    assert a.stats["routine_generated"] == 30 * 5      # t = 0, 60, 120, 180, 240
    assert b.stats["routine_generated"] == 30 * 60


def test_sensor_death_suppression_is_counted_and_common():
    a = sim.run(seed=46, scenario=scn.preset("sensor-death"), method="mrhof")
    b = sim.run(seed=46, scenario=scn.preset("sensor-death"), method="predictive")
    assert a.stats["alarms_suppressed"] == b.stats["alarms_suppressed"]
    assert a.stats["routine_suppressed"] == b.stats["routine_suppressed"] == 2  # t=180, 240
    supp = [k for k, v in a.alarm_outcomes().items() if v == "suppressed"]
    assert all(k[0] == 17 and float(k[1]) >= 150 for k in supp)
    assert a.offered_alarm_miss_rate >= a.alarm_miss_rate


def test_loss_and_weight_models():
    assert hop_loss(1.0) == 0.0
    assert hop_loss(3.0) == pytest.approx((2 / 3) ** 4)
    # ChatGPT's example: one ETX-3 hop vs two ETX-1.6 hops
    assert hop_weight(3.0) > 2 * hop_weight(1.6)


def test_tuned_mrhof_frozen_and_registered():
    import routing_baselines as rb
    assert rb.MRHOF_TUNED_HYSTERESIS in rb.MRHOF_TUNING_GRID
    assert sim.METHODS["mrhof_tuned"].hysteresis == rb.MRHOF_TUNED_HYSTERESIS
    assert sim.METHODS["mrhof"].hysteresis == 1.5


def test_stats_helpers():
    from stats_utils import t_two_sided_p, holm, mcnemar_exact
    assert t_two_sided_p(2.045, 29) == pytest.approx(0.05, abs=1e-3)
    assert t_two_sided_p(0.0, 29) == pytest.approx(1.0)
    assert holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": 0.5}) == pytest.approx(
        {"a": 0.04, "b": 0.09, "c": 0.09, "d": 0.5})
    assert mcnemar_exact(17, 19) == pytest.approx(0.8679, abs=1e-4)


def test_tune_script_refuses_arguments(monkeypatch):
    import tune_mrhof
    monkeypatch.setattr(sys, "argv", ["tune_mrhof.py", "--seeds", "72"])
    with pytest.raises(SystemExit):
        tune_mrhof.main()
