"""Investigate seed 43 topology."""
import sys, os
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SRC_DIR)

import networkx as nx
from network import make_network
from dodag import build_dodag

for seed in [42, 43, 44]:
    print(f"\n=== SEED {seed} ===")
    nodes = make_network(n_random=25, n_far=5, seed=seed)
    gateway = next(n for n in nodes if n.is_gateway)
    sensors = [n for n in nodes if not n.is_gateway]

    g = nx.Graph()
    for n in nodes:
        g.add_node(n.node_id)
    for n in nodes:
        for nb in n.neighbors:
            g.add_edge(n.node_id, nb)

    print(f"  Total nodes: {len(nodes)}")
    print(f"  Total edges: {g.number_of_edges()}")
    print(f"  Is connected: {nx.is_connected(g)}")
    print(f"  Connected components: {nx.number_connected_components(g)}")
    isolated = [n.node_id for n in sensors if not n.neighbors]
    print(f"  Isolated sensors: {isolated}")

    # Gateway reachability per sensor
    unreachable = []
    for n in sensors:
        if not nx.has_path(g, n.node_id, gateway.node_id):
            unreachable.append(n.node_id)
    print(f"  Cannot reach gateway: {unreachable}")

    # Initial DODAG
    dodag = build_dodag(nodes)
    orphans = [nid for nid, info in dodag.items()
               if info["parent"] is None and not nodes[nid].is_gateway]
    inf_rank = [nid for nid, info in dodag.items()
                if info["rank"] == float("inf")]
    print(f"  Initial DODAG orphans: {orphans}")
    print(f"  Infinite rank nodes: {inf_rank}")