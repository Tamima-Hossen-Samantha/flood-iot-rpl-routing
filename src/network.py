"""
network.py — sensor and gateway placement with rejection sampling.

Generates a 30+1 network on a 200x200 m area. The gateway sits at (0,0).
Random placement can produce layouts where the gateway (or a cluster of
sensors) ends up isolated at the chosen radio range. Instead of pulling
nodes around after the fact — which collapses the topology into an
over-dense cluster — we redraw the whole layout with a different internal
RNG offset until it is connected to the gateway. The outer seed stays the
contract (same seed → same accepted topology).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

RADIO_RANGE_M = 60.0  # meters — 2.4 GHz LLN radio range


@dataclass
class Node:
    node_id: int
    x: float
    y: float
    is_gateway: bool = False
    is_far: bool = False
    neighbors: list[int] = field(default_factory=list)

    def distance_to(self, other: "Node") -> float:
        return math.hypot(self.x - other.x, self.y - other.y)


def _build_candidate(seed_offset: int, n_random: int, n_far: int,
                     width: float, height: float, base_seed: int) -> list[Node]:
    """Build one candidate network using a seed derived from (base_seed, offset).

    Placement logic:
      - Gateway at (0, 0).
      - n_random sensors uniformly in [10, 0.7*width] x [10, 0.7*height].
      - n_far sensors placed just past the current farthest random sensor
        along its direction from the gateway, at 0.85 * RADIO_RANGE_M, with
        a small jitter. These ensure the network has a long tail.
      - Neighbor lists populated from the 60 m radio range.
    """
    rng = random.Random(base_seed * 10000 + seed_offset)
    nodes: list[Node] = [Node(node_id=0, x=0.0, y=0.0, is_gateway=True)]

    for i in range(1, n_random + 1):
        x = rng.uniform(10.0, width * 0.7)
        y = rng.uniform(10.0, height * 0.7)
        nodes.append(Node(node_id=i, x=x, y=y))

    start_id = n_random + 1
    anchor_candidates = [n for n in nodes if not n.is_gateway]
    anchor_candidates.sort(
        key=lambda n: n.distance_to(nodes[0]), reverse=True
    )
    for i in range(n_far):
        anchor = anchor_candidates[i % len(anchor_candidates)]
        dx = anchor.x - nodes[0].x
        dy = anchor.y - nodes[0].y
        norm = math.hypot(dx, dy) or 1.0
        dist = RADIO_RANGE_M * 0.85
        fx = anchor.x + (dx / norm) * dist + rng.uniform(-5, 5)
        fy = anchor.y + (dy / norm) * dist + rng.uniform(-5, 5)
        fx = min(max(fx, 10), width + 30)
        fy = min(max(fy, 10), height + 30)
        nodes.append(Node(node_id=start_id + i, x=fx, y=fy, is_far=True))

    # Populate neighbor lists by radio range.
    for a in nodes:
        for b in nodes:
            if a.node_id != b.node_id and a.distance_to(b) <= RADIO_RANGE_M:
                a.neighbors.append(b.node_id)

    return nodes


def make_network(n_random: int = 25, n_far: int = 5,
                 width: float = 200.0, height: float = 200.0,
                 seed: int = 42) -> list[Node]:
    """Generate a 30+1 sensor network.

    If a candidate layout is not fully connected to the gateway, redraw
    with a different internal RNG offset and try again. All coordinates
    respect the placement bounds and all neighbor links respect
    RADIO_RANGE_M (60 m). The same `seed` always yields the same accepted
    topology.

    Raises:
        RuntimeError if no connected layout is found within MAX_ATTEMPTS.
    """
    import networkx as _nx

    MAX_ATTEMPTS = 100
    for attempt in range(MAX_ATTEMPTS):
        nodes = _build_candidate(attempt, n_random, n_far,
                                 width, height, seed)
        g = _nx.Graph()
        for n in nodes:
            g.add_node(n.node_id)
        for n in nodes:
            for nb in n.neighbors:
                g.add_edge(n.node_id, nb)
        if _nx.is_connected(g):
            return nodes

    raise RuntimeError(
        f"make_network(seed={seed}): could not generate connected network "
        f"in {MAX_ATTEMPTS} attempts"
    )