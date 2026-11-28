"""Hello MQTT: publish 5 messages to the 'hello/world' topic, then exit."""

import time
import paho.mqtt.client as mqtt

BROKER = "localhost"
PORT = 1883
TOPIC = "hello/world"


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect(BROKER, PORT, keepalive=60)
    client.loop_start()

    for i in range(1, 6):
        message = f"Hello MQTT message #{i}"
        result = client.publish(TOPIC, message, qos=1)
        result.wait_for_publish(timeout=5)
        print(f"Published: {message}")
        time.sleep(1)

    client.loop_stop()
    client.disconnect()
    print("Done.")


if __name__ == "__main__":
    main()