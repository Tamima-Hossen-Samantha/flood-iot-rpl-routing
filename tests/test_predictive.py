import random

from network import Node
from routing_predictive import PredictiveRouter, MIN_SPAN_S, PREDICTION_HORIZON_S


class Env:
    def __init__(self):
        self.now = 0.0


class Battery:
    dead_sensors = set()

    def drain(self, *a, **k):
        pass


def make_router():
    gw = Node(0, 0, 0, is_gateway=True, neighbors=[1, 2])
    a = Node(1, 30, 0, neighbors=[0, 2, 3])
    b = Node(2, 0, 30, neighbors=[0, 1, 3])
    s = Node(3, 30, 30, neighbors=[1, 2])
    nodes = [gw, a, b, s]
    by_id = {n.node_id: n for n in nodes}
    dodag = {0: {"rank": 0.0, "parent": None}, 1: {"rank": 1.5, "parent": 0},
             2: {"rank": 1.5, "parent": 0}, 3: {"rank": 3.0, "parent": 1}}
    r = PredictiveRouter(nodes, by_id, dodag, random.Random(1), Battery())
    env = Env()
    r.bind_env(env)
    return r, env


def test_falls_back_to_persistence_with_immature_history():
    r, env = make_router()
    for t, attempts in [(0, 1), (5, 2)]:       # 2 samples, 5 s span: immature
        env.now = t
        r.update_measured_etx(3, 1, attempts, True)
    assert not r._history_is_mature(3, 1)
    assert r.predicted_etx(3, 1) == r.measured_etx[3][1]


def test_rising_trend_is_extrapolated_and_capped():
    r, env = make_router()
    for t, attempts in [(0, 1), (10, 2), (20, 3), (30, 4)]:
        env.now = t
        r.update_measured_etx(3, 1, attempts, True)
    assert r._history_is_mature(3, 1)
    cur = r.measured_etx[3][1]
    pred = r.predicted_etx(3, 1)
    assert cur < pred <= 2.0 * cur


def test_maturity_needs_min_span():
    r, env = make_router()
    for t in (0, 1, 2, 3, 4):
        env.now = t
        r.update_measured_etx(3, 1, 2, True)
    assert (4 - 0) < MIN_SPAN_S
    assert not r._history_is_mature(3, 1)


def test_cold_start_no_predictive_switch():
    """With no mature history on the current parent, only the measured MRHOF
    hysteresis can trigger a switch."""
    r, env = make_router()
    env.now = 10.0
    r.measured_etx[3][1] = 2.0
    r.measured_etx[3][2] = 1.6      # better, but below hysteresis 1.5
    assert r.choose_parent(3) == 1
    assert r.predictive_decisions[-1][-2] == "no_signal"
