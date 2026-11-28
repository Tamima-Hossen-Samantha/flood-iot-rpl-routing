"""CSV loggers for messages and switch events."""

import csv
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
os.makedirs(DATA_DIR, exist_ok=True)


class MessageLogger:
    def __init__(self):
        self.events: list[list] = []

    def log(self, msg: dict, status: str, drop_reason: str = ""):
        # Caller must set env.now externally; we accept the caller passing time
        pass

    def make_log_fn(self, env):
        def _log(msg: dict, status: str, drop_reason: str = ""):
            event_time = env.now
            arrived_at = event_time if status in ("on_time", "late", "delivered") else ""
            self.events.append([
                msg["id"], msg["source"], msg["type"],
                f"{msg['generated']:.3f}",
                f"{msg['deadline']:.3f}" if msg["deadline"] is not None else "",
                f"{event_time:.3f}",
                f"{arrived_at:.3f}" if arrived_at else "",
                status, drop_reason,
                " -> ".join(str(p) for p in msg["path"]),
            ])
        return _log

    def save(self, path: str):
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["msg_id", "sensor_id", "msg_type",
                        "generated_at_s", "deadline_at_s",
                        "event_at_s", "arrived_at_s",
                        "status", "drop_reason", "path"])
            w.writerows(self.events)


def save_switches(path: str, switch_events: list):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["time_s", "node", "old_parent", "new_parent",
                    "old_link_etx", "old_parent_rank",
                    "new_link_etx", "new_parent_rank",
                    "old_cost", "new_cost", "improvement", "reason"])
        w.writerows(switch_events)