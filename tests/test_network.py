import networkx as nx
import pytest

from network import make_network, RADIO_RANGE_M


@pytest.mark.parametrize("seed", range(42, 132))
def test_connected_and_in_range(seed):
    nodes = make_network(seed=seed)
    assert len(nodes) == 31
    g = nx.Graph()
    g.add_nodes_from(n.node_id for n in nodes)
    by_id = {n.node_id: n for n in nodes}
    for n in nodes:
        for nb in n.neighbors:
            assert n.distance_to(by_id[nb]) <= RADIO_RANGE_M
            g.add_edge(n.node_id, nb)
    assert nx.is_connected(g)


def test_same_seed_same_topology():
    a = make_network(seed=50)
    b = make_network(seed=50)
    assert [(n.x, n.y) for n in a] == [(n.x, n.y) for n in b]


def test_different_seed_different_topology():
    a = make_network(seed=50)
    b = make_network(seed=51)
    assert [(n.x, n.y) for n in a] != [(n.x, n.y) for n in b]
