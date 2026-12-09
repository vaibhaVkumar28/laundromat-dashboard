// ESP32 gateway: reads the washer and dryer rigs and publishes JSON to HiveMQ Cloud over MQTT/TLS.
// Libraries (Arduino Library Manager): PubSubClient by Nick O'Leary.
// Board: ESP32 Dev Module (esp32 core by Espressif).

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>

// ---------- fill these in ----------
const char* WIFI_SSID = "YOUR_WIFI";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* MQTT_HOST = "xxxxxxxx.s1.eu.hivemq.cloud";  // from HiveMQ Cloud console
const int   MQTT_PORT = 8883;
const char* MQTT_USER = "esp32-gateway";                 // HiveMQ "Access Management" credentials
const char* MQTT_PASS = "YOUR_MQTT_PASSWORD";
const unsigned long PUBLISH_MS = 2000;                   // one reading per machine every 2 s
// -----------------------------------

WiFiClientSecure net;
PubSubClient mqtt(net);
unsigned long lastPub = 0;

struct Reading { float temp_c; float vib_g; float current_a; };

// TODO (sensor team): replace these with your real sensor reads.
// Keep the units: temperature in °C, vibration as RMS in g over a short window, current in A.
Reading readWasher() {
  Reading r;
  r.temp_c = 45.0;     // e.g. DS18B20 / thermistor on washer rig
  r.vib_g = 0.30;      // e.g. RMS of MPU6050/ADXL345 samples over ~1 s
  r.current_a = 8.0;   // e.g. ACS712 / SCT-013 RMS current
  return r;
}

Reading readDryer() {
  Reading r;
  r.temp_c = 45.0;
  r.vib_g = 0.30;
  r.current_a = 8.0;
  return r;
}

void connectWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("WiFi");
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  Serial.printf("\nWiFi OK, IP %s\n", WiFi.localIP().toString().c_str());
}

void connectMqtt() {
  while (!mqtt.connected()) {
    String id = "esp32-gw-" + String((uint32_t)ESP.getEfuseMac(), HEX);
    Serial.print("MQTT connecting... ");
    if (mqtt.connect(id.c_str(), MQTT_USER, MQTT_PASS)) {
      Serial.println("OK");
    } else {
      Serial.printf("failed rc=%d, retry in 3 s\n", mqtt.state());
      delay(3000);
    }
  }
}

void publish(const char* machineId, const Reading& r) {
  char topic[64];
  char payload[128];
  snprintf(topic, sizeof(topic), "laundromat/%s/telemetry", machineId);
  snprintf(payload, sizeof(payload), "{\"temp_c\":%.2f,\"vib_g\":%.3f,\"current_a\":%.2f}", r.temp_c, r.vib_g, r.current_a);
  bool ok = mqtt.publish(topic, payload);
  Serial.printf("%s %s %s\n", ok ? "sent" : "FAILED", topic, payload);
}

void setup() {
  Serial.begin(115200);
  // Lab shortcut: encrypts traffic but does not verify the broker certificate.
  // For a real deployment, load the broker's root CA with net.setCACert(...) instead.
  net.setInsecure();
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setKeepAlive(30);
}

void loop() {
  connectWifi();
  connectMqtt();
  mqtt.loop();
  if (millis() - lastPub >= PUBLISH_MS) {
    lastPub = millis();
    publish("washer-01", readWasher());
    publish("dryer-01", readDryer());
  }
}
