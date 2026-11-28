"""Step 4: subscribes to all flood/* topics and prints what arrives."""

import json
import paho.mqtt.client as mqtt

BROKER = "localhost"
PORT = 1883


def on_connect(client, userdata, flags, rc, properties):
    if rc == 0:
        print(f"Connected to broker at {BROKER}:{PORT}")
        client.subscribe("flood/#")  # all flood topics
        print("Subscribed to flood/#. Waiting for messages... (Ctrl+C to stop)")
    else:
        print(f"Connection failed: rc={rc}")


def on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload.decode("utf-8"))
        print(f"[{data['timestamp_s']:>6.1f}s] {msg.topic}  "
              f"water={data['water_level_m']} m  "
              f"hops={data['hops']}  path: {data['path']}")
    except Exception:
        print(f"[?] {msg.topic}  {msg.payload}")


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER, PORT, keepalive=60)
    client.loop_forever()


if __name__ == "__main__":
    main()