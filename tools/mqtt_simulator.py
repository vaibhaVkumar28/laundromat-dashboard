"""Pretend to be the ESP32: publish fake washer/dryer readings to your MQTT broker.

Use it to test the full cloud path (broker -> backend -> ML -> dashboard -> alert) before the
hardware is ready.

  pip install paho-mqtt
  python tools/mqtt_simulator.py --host xxxx.s1.eu.hivemq.cloud --user esp32-gateway --password ...
  # type a feature name + Enter while it runs to inject a fault into washer-01:
  #   temp_c / vib_g / current_a
"""
import argparse
import json
import random
import sys
import threading
import time

import paho.mqtt.client as mqtt

BASE = {"temp_c": (45, 2), "vib_g": (0.3, 0.05), "current_a": (8, 0.5)}
FAULT = {"temp_c": 14, "vib_g": 0.35, "current_a": 4}

ap = argparse.ArgumentParser()
ap.add_argument("--host", required=True)
ap.add_argument("--port", type=int, default=8883)
ap.add_argument("--user")
ap.add_argument("--password")
ap.add_argument("--no-tls", action="store_true")
ap.add_argument("--interval", type=float, default=2.0)
args = ap.parse_args()

fault = {"feature": None, "left": 0}


def keyboard():
    for line in sys.stdin:
        f = line.strip()
        if f in FAULT:
            fault.update(feature=f, left=15)
            print(f">>> injecting {f} fault into washer-01 for 15 readings")


c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{random.randint(0, 9999)}")
if args.user:
    c.username_pw_set(args.user, args.password)
if not args.no_tls:
    c.tls_set()
c.connect(args.host, args.port, 30)
c.loop_start()
threading.Thread(target=keyboard, daemon=True).start()
print("publishing... (type temp_c / vib_g / current_a + Enter to inject a fault)")

while True:
    for mid in ("washer-01", "dryer-01"):
        d = {k: round(m + s * random.gauss(0, 1), 3) for k, (m, s) in BASE.items()}
        if mid == "washer-01" and fault["left"] > 0:
            d[fault["feature"]] += FAULT[fault["feature"]]
            fault["left"] -= 1
        c.publish(f"laundromat/{mid}/telemetry", json.dumps(d), qos=1)
    time.sleep(args.interval)
