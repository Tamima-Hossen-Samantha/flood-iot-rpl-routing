"""Diagnostic checks for the Step 2 network: find the bugs ChatGPT flagged."""

import math
import networkx as nx
from network import make_network

def main():
    nodes = make_network(n_random=25, n_far=5, seed=42)
    gateway = next(n for n in nodes if n.is_gateway)
    sensors = [n for n in nodes if not n.is_gateway]

    print(f"Gateway: id={gateway.node_id}, position=({gateway.x}, {gateway.y})")
    print()

    # 1. Compare distance via nodes[0] vs via the explicit gateway.
    print("=== 1. Distance sanity check ===")
    for n in sensors:
        d_via_zero = n.distance_to(nodes[0])
        d_via_gateway = n.distance_to(gateway)
        d_raw = math.hypot(n.x - gateway.x, n.y - gateway.y)
        flag = "" if abs(d_raw - d_via_gateway) < 0.01 else "  <-- MISMATCH"
        print(f"Node {n.node_id:2d} at ({n.x:6.1f}, {n.y:6.1f}): "
              f"distance_to(nodes[0])={d_via_zero:6.1f}  "
              f"distance_to(gateway)={d_via_gateway:6.1f}  "
              f"raw hypot={d_raw:6.1f}{flag}")

    # 2. Gateway reachability: can every sensor reach the gateway through hops?
    print()
    print("=== 2. Gateway reachability (via networkx) ===")
    g = nx.Graph()
    for n in nodes:
        g.add_node(n.node_id)
    for n in nodes:
        for nb in n.neighbors:
            g.add_edge(n.node_id, nb)
    print(f"Graph is fully connected: {nx.is_connected(g)}")
    unreachable = [n.node_id for n in sensors
                   if not nx.has_path(g, n.node_id, gateway.node_id)]
    if unreachable:
        print(f"WARNING: cannot reach the gateway: {unreachable}")
    else:
        print("All sensors can reach the gateway through some path.")

    # 3. Articulation points: whose removal breaks the network?
    print()
    print("=== 3. Articulation points (true single points of failure) ===")
    arts = sorted(nx.articulation_points(g))
    if arts:
        print(f"Removing any of these splits the network: {arts}")
    else:
        print("No articulation points. The network is robustly connected.")

    # 4. Neighbor-count summary.
    print()
    print("=== 4. Neighbor counts per sensor ===")
    for n in sensors:
        flag = "  <-- far" if n.is_far else ""
        print(f"Node {n.node_id:2d}: {len(n.neighbors)} neighbors{flag}")


if __name__ == "__main__":
    main()