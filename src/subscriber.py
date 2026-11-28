"""Subscribe to every flood topic and print arrivals.

Topic layout (set by sim.make_mqtt_publisher):
    flood/<run_id>/<method>/sensor<id>/<routine|alarm>

Usage:
    python src/subscriber.py            # everything
    python src/subscriber.py alarm      # alarms only
"""

import json
import sys

import paho.mqtt.client as mqtt

from config import BROKER, PORT

ONLY_TYPE = sys.argv[1] if len(sys.argv) > 1 else None


def on_connect(client, userdata, flags, rc, properties):
    if rc == 0:
        topic = f"flood/+/+/+/{ONLY_TYPE}" if ONLY_TYPE else "flood/#"
        client.subscribe(topic)
        print(f"Connected to {BROKER}:{PORT}, subscribed to {topic} (Ctrl+C to stop)")
    else:
        print(f"Connection failed: rc={rc}")


def on_message(client, userdata, msg):
    try:
        d = json.loads(msg.payload.decode("utf-8"))
        print(f"[{d['sim_time_s']:>7.2f}s] {d['method']:<11} sensor {d['sensor_id']:>2} "
              f"{d['type']:<7} {d['status']:<9} water={d['water_level']:.2f} m  "
              f"latency={d['latency_ms']:.0f} ms  hops={d['hops']}")
    except Exception:
        print(f"[?] {msg.topic}  {msg.payload[:120]!r}")


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER, PORT, keepalive=60)
    client.loop_forever()


if __name__ == "__main__":
    main()
