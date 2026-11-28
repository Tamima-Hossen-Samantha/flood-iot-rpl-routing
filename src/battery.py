"""Battery drain and dead-sensor handling."""

import math
from config import INITIAL_BATTERY


class BatteryManager:
    def __init__(self, nodes, by_id, parent, rank):
        self.by_id = by_id
        self.parent = parent  # shared reference to sim.parent dict
        self.rank = rank      # shared reference to sim.rank dict
        self.battery = {
            n.node_id: INITIAL_BATTERY if not n.is_gateway else float("inf")
            for n in nodes
        }
        self.dead_sensors: set[int] = set()
        self.env = None  # set by sim before use

    def drain(self, node_id: int, cost: float, reason: str) -> None:
        if self.by_id[node_id].is_gateway:
            return
        self.battery[node_id] = max(0.0, self.battery[node_id] - cost)
        if self.battery[node_id] <= 0 and node_id not in self.dead_sensors:
            self.dead_sensors.add(node_id)
            if self.env is not None:
                print(f"[t={self.env.now:.1f}s] sensor {node_id} battery DEAD ({reason})")
            for child_id, parent_id in list(self.parent.items()):
                if parent_id == node_id:
                    self.parent[child_id] = None
                    self.rank[child_id] = math.inf

    def summary(self):
        remaining = [b for nid, b in self.battery.items()
                     if not self.by_id[nid].is_gateway]
        return {
            "alive": len([b for b in remaining if b > 0]),
            "total": len(remaining),
            "dead": sorted(self.dead_sensors),
            "min": min(remaining) if remaining else 0,
            "avg": sum(remaining) / len(remaining) if remaining else 0,
            "max": max(remaining) if remaining else 0,
        }