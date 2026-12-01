import pytest

import scenarios as scn
from dodag import link_etx
from network import Node


class Env:
    def __init__(self, now=0.0):
        self.now = now


A = Node(17, 0.0, 0.0)
P = Node(3, 30.0, 0.0)     # initial parent
Q = Node(5, 0.0, 30.0)     # other neighbour
BASE = link_etx(A, P)


@pytest.mark.parametrize("t,factor", [(0, 1.0), (59.9, 1.0), (60, 1.0), (120, 2.5),
                                      (180, 4.0), (250, 4.0)])
def test_single_link_ramp(t, factor):
    env = Env(t)
    f = scn.make_effective_etx(env, scn.preset("single-link"), {17: 3})
    assert f(A, P) == pytest.approx(BASE * factor)
    assert f(A, Q) == pytest.approx(link_etx(A, Q))      # other links untouched
    assert f(P, A) == pytest.approx(BASE)                # reverse direction untouched


def test_all_links_degrades_every_outgoing_link():
    env = Env(120)
    f = scn.make_effective_etx(env, scn.preset("all-links"), {17: 3})
    assert f(A, P) == pytest.approx(BASE * 2.5)
    assert f(A, Q) == pytest.approx(link_etx(A, Q) * 2.5)
    assert f(P, A) == pytest.approx(BASE)


def test_kill_boundary():
    cfg = scn.preset("sensor-death")
    assert not scn.is_dead(cfg, 17, 149.99)
    assert scn.is_dead(cfg, 17, 150.0)
    assert not scn.is_dead(cfg, 3, 200.0)
    f = scn.make_effective_etx(Env(150.0), cfg, {17: 3})
    assert f(A, P) == scn.DEAD_LINK_ETX
    assert f(P, A) == scn.DEAD_LINK_ETX


def test_stable_is_identity():
    f = scn.make_effective_etx(Env(120), scn.preset("stable"), {17: 3})
    assert f(A, P) == pytest.approx(BASE)


def test_custom_matches_preset():
    c = scn.custom("weaken-parent", target=17, start_s=60, end_s=180, multiplier=4.0)
    p = scn.preset("single-link")
    assert (c.action, c.start_s, c.end_s, c.multiplier, c.flood) == \
           (p.action, p.start_s, p.end_s, p.multiplier, p.flood)


def test_flood_window():
    assert scn.flood_window(scn.preset("single-link"), 40.0) == (20.0, 180.0)
    assert scn.flood_window(scn.preset("stable"), 40.0) is None


def test_invalid_config_rejected():
    with pytest.raises(ValueError):
        scn.custom("weaken-all", target=17, start_s=100, end_s=50)
    with pytest.raises(ValueError):
        scn.ScenarioConfig(action="explode")


def test_multi_event_combines_and_kills():
    weak = scn.custom("weaken-all", target=17, start_s=60, end_s=180, multiplier=4.0)
    weak2 = scn.custom("weaken-parent", target=17, start_s=60, end_s=180, multiplier=2.0)
    kill = scn.custom("kill", target=3, start_s=100)
    cfg = scn.multi([weak, weak2, kill])
    assert len(scn.events(cfg)) == 3
    f = scn.make_effective_etx(Env(120), cfg, {17: 3})
    # link to the initial parent 3: 3 is dead at t=120
    assert f(A, P) == scn.DEAD_LINK_ETX
    f90 = scn.make_effective_etx(Env(90), cfg, {17: 3})
    # before the kill: weaken-all (x1.75 at t=90) * weaken-parent (x1.25)
    assert f90(A, P) == pytest.approx(BASE * 1.75 * 1.25)
    assert f90(A, Q) == pytest.approx(link_etx(A, Q) * 1.75)
    assert scn.is_dead(cfg, 3, 100) and not scn.is_dead(cfg, 17, 299)
    assert scn.flood_windows(cfg, 40.0) == [(17, 20.0, 180.0), (17, 20.0, 180.0)]


def test_multi_empty_is_stable():
    assert scn.multi([]).action == "none"


def test_multi_event_run_two_floods_and_alarm_knobs():
    import sim
    cfg = scn.multi([scn.custom("weaken-all", target=17, start_s=60, end_s=180),
                     scn.custom("weaken-parent", target=9, start_s=40, end_s=160)])
    r = sim.run(seed=42, scenario=cfg, method="mrhof")
    base = sim.run(seed=42, scenario=scn.preset("stable"), method="mrhof")
    by_sensor = lambda res, s: sum(1 for k in res.alarm_outcomes() if k[0] == s)
    assert by_sensor(r, 9) > by_sensor(base, 9)       # flood raises alarm rate at 9 too
    more = sim.run(seed=42, scenario=scn.preset("stable"), method="mrhof", alarm_rate_scale=3.0)
    assert more.stats["alarms_generated"] > base.stats["alarms_generated"]
    strict = sim.run(seed=42, scenario=scn.preset("stable"), method="mrhof", alarm_deadline_s=0.05)
    assert strict.stats["alarms_late"] > base.stats["alarms_late"]
