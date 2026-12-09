"""Data sources: MQTT subscriber (real ESP32) and a built-in simulator (demo without hardware)."""
import json
import random
import threading
import time

from . import config

FAULT_DELTA = {"temp_c": 14.0, "vib_g": 0.35, "current_a": 4.0}


class Simulator:
    def __init__(self, engine):
        self.engine = engine
        self.fault = {}  # machine_id -> (feature, readings_left)
        self.stop = threading.Event()

    def inject(self, mid, feature, readings=15):
        self.fault[mid] = (feature, readings)

    def run(self):
        while not self.stop.is_set():
            for mid in list(self.engine.machines):
                d = {f: m + s * random.gauss(0, 1) for f, (m, s) in config.DEFAULT_BASELINE.items()}
                if mid in self.fault:
                    f, left = self.fault[mid]
                    d[f] += FAULT_DELTA[f]
                    self.fault[mid] = (f, left - 1)
                    if left - 1 <= 0:
                        del self.fault[mid]
                try:
                    self.engine.process(mid, d)
                except Exception as e:
                    print("sim process error:", e)
            self.stop.wait(config.SIM_INTERVAL_S)


def start_mqtt(engine):
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"dashboard-{random.randint(0, 99999)}")
    if config.MQTT_USER:
        client.username_pw_set(config.MQTT_USER, config.MQTT_PASS)
    if config.MQTT_TLS:
        client.tls_set()  # uses the system CA store; HiveMQ Cloud certs are publicly trusted
    client.reconnect_delay_set(min_delay=1, max_delay=30)

    def on_connect(c, userdata, flags, reason_code, properties):
        print("MQTT connected:", reason_code)
        c.subscribe(config.MQTT_TOPIC, qos=1)

    def on_message(c, userdata, msg):
        # topic: laundromat/<machine_id>/telemetry
        parts = msg.topic.split("/")
        if len(parts) < 3:
            return
        try:
            data = json.loads(msg.payload.decode())
            engine.process(parts[1], data)
        except Exception as e:
            print("bad message on", msg.topic, e)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(config.MQTT_HOST, config.MQTT_PORT, keepalive=30)
    client.loop_start()
    return client
