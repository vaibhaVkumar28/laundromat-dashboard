"""All settings come from environment variables so the same code runs locally and on Render."""
import os


def _env(key, default=None):
    v = os.environ.get(key)
    return default if v is None or v == "" else v


# MQTT broker (e.g. HiveMQ Cloud Serverless: port 8883, TLS, username/password)
MQTT_HOST = _env("MQTT_HOST")
MQTT_PORT = int(_env("MQTT_PORT", "8883"))
MQTT_USER = _env("MQTT_USER")
MQTT_PASS = _env("MQTT_PASS")
MQTT_TLS = _env("MQTT_TLS", "1") == "1"
MQTT_TOPIC = _env("MQTT_TOPIC", "laundromat/+/telemetry")

# SIMULATE=1 makes the backend generate fake readings itself (no ESP32/broker needed)
SIMULATE = _env("SIMULATE", "0") == "1"
SIM_INTERVAL_S = float(_env("SIM_INTERVAL_S", "2"))

# Storage: SQLite by default; set DATABASE_URL=postgresql://... to keep data across restarts
DATABASE_URL = _env("DATABASE_URL", "")
SQLITE_PATH = _env("SQLITE_PATH", "data.db")
RETENTION_DAYS = int(_env("RETENTION_DAYS", "8"))

# ML
TRAIN_SAMPLES = int(_env("TRAIN_SAMPLES", "150"))  # normal readings per machine before the model is trained
ALERT_THRESHOLD = float(_env("ALERT_THRESHOLD", "0.6"))
CRITICAL_THRESHOLD = float(_env("CRITICAL_THRESHOLD", "0.85"))
ALERT_CONSECUTIVE = int(_env("ALERT_CONSECUTIVE", "3"))  # readings in a row above threshold before alerting
ALERT_COOLDOWN_S = int(_env("ALERT_COOLDOWN_S", "600"))  # no repeat alert for same machine+cause within this
RESOLVE_AFTER_NORMAL = int(_env("RESOLVE_AFTER_NORMAL", "30"))  # normal readings in a row that auto-resolve alerts
OFFLINE_AFTER_S = int(_env("OFFLINE_AFTER_S", "60"))

# Alerts to phones (optional)
TELEGRAM_BOT_TOKEN = _env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = _env("TELEGRAM_CHAT_ID")

# Security (optional but recommended once deployed)
APP_PASSWORD = _env("APP_PASSWORD", "")  # protects the dashboard + API with HTTP basic auth (user: admin)
INGEST_KEY = _env("INGEST_KEY", "")  # required header X-Ingest-Key for POST /api/ingest/{machine}

# Local time offset for daily trend buckets (IST = +330 min)
TZ_OFFSET_MIN = int(_env("TZ_OFFSET_MIN", "330"))

# Known machines: "id:type,id:type". Unknown ids that publish data are added automatically.
MACHINES = {}
for part in _env("MACHINES", "washer-01:washer,dryer-01:dryer").split(","):
    if ":" in part:
        mid, mtype = part.split(":", 1)
        MACHINES[mid.strip()] = mtype.strip()

# Values used only until each machine's own baseline has been learned.
# Replace with your rigs' real normal readings.
DEFAULT_BASELINE = {
    "temp_c": (float(_env("BASE_TEMP_MEAN", "45")), float(_env("BASE_TEMP_STD", "2"))),
    "vib_g": (float(_env("BASE_VIB_MEAN", "0.3")), float(_env("BASE_VIB_STD", "0.05"))),
    "current_a": (float(_env("BASE_CUR_MEAN", "8")), float(_env("BASE_CUR_STD", "0.5"))),
}
