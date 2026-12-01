"""Paced ("live") simulation runs feeding an arrival list, for the dashboard.

Each selected method runs in its own thread on a simpy RealtimeEnvironment, so
messages arrive at a watchable speed instead of in one burst.

If an MQTT broker is reachable, every delivered message is published to
    flood/<run_id>/<method>/sensor<id>/<type>
and a subscriber on flood/<run_id>/# fills the feed: the feed shows what the
broker actually received (true end-to-end path). Without a broker, deliveries
go straight into the feed and `source` says "local (no broker)".

Only messages that reach the gateway appear (that is what a subscriber sees);
lost alarms are visible in the dashboard's other tabs.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections import deque

import sim
from config import BROKER, PORT


def broker_available(host: str = BROKER, port: int = PORT, timeout: float = 2.0) -> bool:
    import socket
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class LiveFeed:
    def __init__(self, maxlen: int = 400):
        self.messages: deque = deque(maxlen=maxlen)
        self.lock = threading.Lock()
        self.counts: dict = {}
        self.done: dict = {}
        self.errors: list = []
        self.source = "idle"
        self.run_id = ""
        self.started_at = 0.0
        self._sub = None

    # ---------- internal ----------
    def _record(self, d: dict):
        with self.lock:
            self.messages.appendleft(d)
            c = self.counts.setdefault(d["method"], {"routine": 0, "alarm": 0,
                                                     "alarm_on_time": 0, "alarm_late": 0})
            c[d["type"]] += 1
            if d["type"] == "alarm":
                c["alarm_on_time" if d["status"] == "on_time" else "alarm_late"] += 1

    def _start_subscriber(self, host, port):
        import paho.mqtt.client as mqtt
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

        def on_message(_c, _u, msg):
            try:
                self._record(json.loads(msg.payload.decode("utf-8")))
            except Exception as e:  # malformed payload
                self.errors.append(f"bad payload on {msg.topic}: {e}")

        client.on_message = on_message
        client.connect(host, port, keepalive=60)
        client.subscribe(f"flood/{self.run_id}/#", qos=1)
        client.loop_start()
        self._sub = client

    def _run_method(self, method, seed, scenario, routine, factor, use_broker, host, port):
        close = lambda: None
        try:
            if use_broker:
                on_deliver, close = sim.make_mqtt_publisher(method, self.run_id, host, port)
                if on_deliver is None:      # broker vanished between check and connect
                    use_broker = False
            if not use_broker:
                def on_deliver(msg, status, latency_s, _m=method):
                    self._record({
                        "run_id": self.run_id, "method": _m, "sensor_id": msg["source"],
                        "type": msg["type"], "water_level": msg["water"],
                        "latency_ms": round(latency_s * 1000, 1), "status": status,
                        "hops": len(msg["path"]) - 1, "path": msg["path"],
                        "sim_time_s": round(msg["generated"] + latency_s, 2),
                    })
            sim.run(seed=seed, scenario=scenario, method=method, on_deliver=on_deliver,
                    realtime_factor=factor, routine_interval_s=routine)
        except Exception as e:
            self.errors.append(f"{method}: {e!r}")
        finally:
            close()
            self.done[method] = True

    # ---------- public ----------
    def start(self, seed, scenario, methods, routine, factor=0.05,
              host: str = BROKER, port: int = PORT, prefer_broker: bool = True):
        self.run_id = uuid.uuid4().hex[:8]
        self.messages.clear()
        self.counts = {m: {"routine": 0, "alarm": 0, "alarm_on_time": 0, "alarm_late": 0}
                       for m in methods}
        self.done = {m: False for m in methods}
        self.errors = []
        self.started_at = time.time()
        use_broker = prefer_broker and broker_available(host, port)
        if use_broker:
            try:
                self._start_subscriber(host, port)
            except Exception as e:
                self.errors.append(f"subscriber: {e!r}")
                use_broker = False
        self.source = f"MQTT broker {host}:{port}" if use_broker else "local (no broker)"
        for m in methods:
            threading.Thread(target=self._run_method,
                             args=(m, seed, scenario, routine, factor, use_broker, host, port),
                             daemon=True).start()

    @property
    def finished(self) -> bool:
        return bool(self.done) and all(self.done.values())

    def stop_subscriber(self):
        if self._sub is not None:
            self._sub.loop_stop()
            self._sub.disconnect()
            self._sub = None

    def snapshot(self, n: int = 30):
        with self.lock:
            return list(self.messages)[:n], {k: dict(v) for k, v in self.counts.items()}
