"""CSV helpers for messages, switch events and predictive decisions."""

import csv
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")

MESSAGE_HEADER = ["msg_id", "sensor_id", "msg_type",
                  "generated_at_s", "deadline_at_s",
                  "event_at_s", "arrived_at_s",
                  "status", "drop_reason", "path"]

SWITCH_HEADER = ["time_s", "node", "old_parent", "new_parent",
                 "old_link_etx", "old_parent_rank",
                 "new_link_etx", "new_parent_rank",
                 "old_cost", "new_cost", "improvement", "reason"]

DECISION_HEADER = ["time_s", "node", "current_parent", "evaluated_cand", "final_target",
                   "pred_etx_current", "pred_etx_cand",
                   "meas_etx_current", "meas_etx_cand",
                   "meas_cost_current", "meas_cost_cand",
                   "pred_cost_current", "pred_cost_cand",
                   "urgency", "benefit", "cost", "net",
                   "decision", "reason",
                   "measured_hysteresis_would_fire"]


class MessageLogger:
    """Collects one row per message outcome (delivered / late / lost ...)."""

    def __init__(self):
        self.events: list[list] = []

    def make_log_fn(self, env):
        def _log(msg: dict, status: str, drop_reason: str = ""):
            event_time = env.now
            delivered = status in ("on_time", "late", "delivered")
            self.events.append([
                msg["id"], msg["source"], msg["type"],
                f"{msg['generated']:.3f}",
                f"{msg['deadline']:.3f}" if msg["deadline"] is not None else "",
                f"{event_time:.3f}",
                f"{event_time:.3f}" if delivered else "",
                status, drop_reason,
                " -> ".join(str(p) for p in msg["path"]),
            ])
        return _log

    def save(self, path: str):
        _write(path, MESSAGE_HEADER, self.events)


def _write(path, header, rows):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def save_switches(path: str, switch_events: list):
    _write(path, SWITCH_HEADER, switch_events)


def save_decisions(path: str, decisions: list):
    _write(path, DECISION_HEADER, decisions)
