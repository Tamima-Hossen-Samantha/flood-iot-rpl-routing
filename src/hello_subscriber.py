"""Hello MQTT: listen for messages on the 'hello/world' topic and print them."""

import paho.mqtt.client as mqtt

BROKER = "localhost"
PORT = 1883
TOPIC = "hello/world"


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        print(f"Connected to broker at {BROKER}:{PORT}")
        client.subscribe(TOPIC)
        print(f"Subscribed to '{TOPIC}'. Waiting for messages... (Ctrl+C to stop)")
    else:
        print(f"Connection failed: reason_code={reason_code}")


def on_message(client, userdata, msg):
    payload = msg.payload.decode("utf-8")
    print(f"[{msg.topic}] {payload}")


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER, PORT, keepalive=60)
    client.loop_forever()


if __name__ == "__main__":
    main()