"""Step 3: form the DODAG (RPL tree) using MRHOF-style parent selection.

- Compute ETX per link from distance (placeholder until real traffic).
- Each sensor picks the parent that gives the smallest total path ETX.
- Draw the tree with arrows pointing from child to parent.
"""

from __future__ import annotations
import math
import heapq
import matplotlib.pyplot as plt
import os
from network import make_network, Node, RADIO_RANGE_M


# ETX model for Step 3:
#   base ETX = 1 at distance 0, grows smoothly, high near radio range.
#   ETX(d) = 1 + 2 * (d / RADIO_RANGE_M)^2
# At d = 0.3*range  -> ETX ~ 1.18
# At d = 0.6*range  -> ETX ~ 1.72
# At d = 0.9*range  -> ETX ~ 2.62
# At d = 1.0*range  -> ETX = 3.00
def link_etx(node_a: Node, node_b: Node) -> float:
    d = node_a.distance_to(node_b)
    return 1.0 + 2.0 * (d / RADIO_RANGE_M) ** 2


def build_dodag(nodes: list[Node]) -> dict[int, dict]:
    """Compute rank and preferred parent for every sensor.

    Uses Dijkstra from the gateway outward. The gateway starts with rank 0,
    every other node gets rank = parent's rank + ETX(me, parent) for the
    cheapest candidate parent.

    Returns a dict keyed by node_id with fields:
        rank    (float) - total path ETX to the gateway
        parent  (int or None) - preferred parent node id
    """
    gateway = next(n for n in nodes if n.is_gateway)
    by_id = {n.node_id: n for n in nodes}

    # Dijkstra: (current_rank, node_id, parent_id)
    rank: dict[int, float] = {gateway.node_id: 0.0}
    parent: dict[int, int | None] = {gateway.node_id: None}
    heap: list[tuple[float, int, int | None]] = [(0.0, gateway.node_id, None)]

    while heap:
        cur_rank, nid, par = heapq.heappop(heap)
        if cur_rank > rank.get(nid, math.inf):
            continue
        parent[nid] = par
        node = by_id[nid]
        for nb_id in node.neighbors:
            nb = by_id[nb_id]
            new_rank = cur_rank + link_etx(node, nb)
            if new_rank < rank.get(nb_id, math.inf):
                rank[nb_id] = new_rank
                heapq.heappush(heap, (new_rank, nb_id, nid))

    return {nid: {"rank": rank.get(nid, math.inf),
                  "parent": parent.get(nid)} for nid in by_id}


def draw_dodag(nodes: list[Node], dodag: dict[int, dict],
               out_path: str | None = None) -> None:
    if out_path is None:
        # Resolve to <project-root>/data/step3_dodag.png regardless of cwd.
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out_path = os.path.join(project_root, "data", "step3_dodag.png")
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
    """Draw nodes, light-gray neighbor links, and thick parent arrows."""
    by_id = {n.node_id: n for n in nodes}
    fig, ax = plt.subplots(figsize=(10, 10))

    # 1. Light gray lines for every possible neighbor link (background).
    drawn: set[tuple[int, int]] = set()
    for a in nodes:
        for nb_id in a.neighbors:
            key = tuple(sorted((a.node_id, nb_id)))
            if key in drawn:
                continue
            drawn.add(key)
            b = by_id[nb_id]
            ax.plot([a.x, b.x], [a.y, b.y], color="lightgray",
                    linewidth=0.5, zorder=1)

    # 2. Red arrows for each sensor -> its chosen parent.
    for n in nodes:
        info = dodag[n.node_id]
        par_id = info["parent"]
        if par_id is None:
            continue
        p = by_id[par_id]
        ax.annotate("", xy=(p.x, p.y), xytext=(n.x, n.y),
                    arrowprops=dict(arrowstyle="->", color="red",
                                    lw=1.8, shrinkA=10, shrinkB=10),
                    zorder=2)

    # 3. The nodes themselves, with rank underneath.
    for n in nodes:
        info = dodag[n.node_id]
        if n.is_gateway:
            ax.scatter(n.x, n.y, s=400, c="red", marker="s",
                       edgecolor="black", zorder=3)
            ax.text(n.x, n.y - 12, "GW\nrank 0.00", ha="center",
                    fontsize=9, fontweight="bold")
        else:
            color = "orange" if n.is_far else "skyblue"
            ax.scatter(n.x, n.y, s=220, c=color,
                       edgecolor="black", zorder=3)
            label = f"{n.node_id}\nrank {info['rank']:.2f}"
            ax.text(n.x, n.y + 5, label, ha="center", fontsize=7)

    # Legend.
    ax.scatter([], [], s=220, c="skyblue", edgecolor="black", label="Sensor")
    ax.scatter([], [], s=220, c="orange", edgecolor="black", label="Far sensor")
    ax.scatter([], [], s=400, c="red", marker="s", edgecolor="black",
               label="Gateway")
    ax.plot([], [], color="lightgray", linewidth=0.8, label="Radio link")
    ax.annotate("", xy=(0.1, 0), xytext=(0, 0),
                arrowprops=dict(arrowstyle="->", color="red", lw=1.8))
    ax.plot([], [], color="red", linewidth=1.8, label="Parent arrow (child→parent)")

    ax.legend(loc="lower right", fontsize=8)
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    n_sensors = len([n for n in nodes if not n.is_gateway])
    ax.set_title(f"RPL DODAG — {n_sensors} sensors + gateway\n"
                 f"MRHOF (lowest total path ETX)")
    ax.grid(True, alpha=0.3)
    ax.set_aspect("equal")
    plt.tight_layout()
    plt.savefig(out_path, dpi=120)
    print(f"Saved DODAG picture to {out_path}")
    plt.show()


def print_dodag(nodes: list[Node], dodag: dict[int, dict]) -> None:
    sensors = sorted((n for n in nodes if not n.is_gateway),
                     key=lambda n: dodag[n.node_id]["rank"])
    print(f"{'Node':>4} | {'Parent':>6} | {'Rank':>6} | "
          f"{'Hops':>4} | {'Far?':>4}")
    print("-" * 42)
    by_id = {n.node_id: n for n in nodes}
    for n in sensors:
        info = dodag[n.node_id]
        hops = 0
        cur = n.node_id
        while dodag[cur]["parent"] is not None:
            hops += 1
            cur = dodag[cur]["parent"]
        par = info["parent"]
        par_str = "GW" if par == 0 else str(par)
        flag = "yes" if n.is_far else ""
        print(f"{n.node_id:>4} | {par_str:>6} | "
              f"{info['rank']:>6.2f} | {hops:>4} | {flag:>4}")


if __name__ == "__main__":
    nodes = make_network(n_random=25, n_far=5, seed=42)
    dodag = build_dodag(nodes)
    print_dodag(nodes, dodag)
    draw_dodag(nodes, dodag)