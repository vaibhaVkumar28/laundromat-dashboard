# Laundromat predictive maintenance – cloud backend + mobile dashboard

```
ESP32 gateway ──MQTT/TLS :8883──► HiveMQ Cloud ──► FastAPI backend (Render)
                                                   ├─ stores readings (SQLite or Postgres)
                                                   ├─ Isolation Forest anomaly score per machine
                                                   ├─ alerts → Telegram + Alerts tab
                                                   └─ serves the mobile web app (PWA)
```

The mobile app has 4 tabs plus a machine detail page:
**Health** (overall + per machine, 7-day trend) · **Predict** (risk per component) ·
**Machine detail** (live sensors, 30-min chart) · **Alerts** (acknowledge) · **Service** (QR scan + maintenance log).

## Folder layout

| Path | What it is |
|---|---|
| `app/main.py` | FastAPI app, REST API, serves `static/` |
| `app/engine.py` | Stores readings, scores them, raises alerts, builds dashboard data |
| `app/ml.py` | Per-machine baseline learning + Isolation Forest |
| `app/ingest.py` | MQTT subscriber and built-in simulator |
| `app/config.py` | All settings (environment variables) |
| `static/` | Mobile web app (no build step): `index.html`, `app.js`, `styles.css`, `qr.html` |
| `firmware/esp32_gateway/` | ESP32 Arduino sketch that publishes to MQTT |
| `tools/mqtt_simulator.py` | Fake ESP32 for testing the full cloud path |
| `render.yaml` | One-click deploy config for Render |

## 1. Run it on your laptop (5 min)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
SIMULATE=1 uvicorn app.main:app --reload    # Windows PowerShell: $env:SIMULATE="1"; uvicorn app.main:app --reload
```

Open http://localhost:8000. With `SIMULATE=1` the backend makes its own fake readings, so you can
see everything without hardware. The first ~150 readings per machine (about 5 minutes) are used to
learn the normal baseline; after that, open a machine and use **Demo: inject a fault** to trigger an alert.

## 2. Create the MQTT broker (HiveMQ Cloud, free)

1. Sign up at https://console.hivemq.cloud and create a **Serverless (Free)** cluster.
2. Copy the cluster URL (looks like `xxxx.s1.eu.hivemq.cloud`). Port is `8883` (TLS).
3. In **Access Management**, create two credentials: `esp32-gateway` and `dashboard-backend`.

## 3. Put the code on GitHub

```bash
git init && git add . && git commit -m "Laundromat dashboard"
git remote add origin https://github.com/<you>/laundromat-dashboard.git
git push -u origin main
```

## 4. Deploy on Render (free)

1. Sign in at https://render.com with GitHub.
2. **New → Blueprint**, pick the repo. Render reads `render.yaml`.
3. Fill in the environment variables it asks for (leave optional ones empty for now):

| Variable | Value |
|---|---|
| `SIMULATE` | `1` to demo without hardware, `0` once the ESP32 is publishing |
| `MQTT_HOST` / `MQTT_USER` / `MQTT_PASS` | HiveMQ cluster URL + `dashboard-backend` credentials |
| `APP_PASSWORD` | Any password. The dashboard then asks for it (user name `admin`). **Set this** – otherwise anyone with the link can acknowledge alerts and edit records. |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | Optional, see step 6 |
| `DATABASE_URL` | Optional Postgres URL, see "Keeping data" below |

4. Deploy. Your app is at `https://<name>.onrender.com`.
5. On your phone, open that link in Chrome → menu → **Add to Home screen**. It now opens like an app.

## 5. Connect the real ESP32

1. Open `firmware/esp32_gateway/esp32_gateway.ino` in Arduino IDE, install **PubSubClient**.
2. Fill in WiFi, `MQTT_HOST`, and the `esp32-gateway` credentials.
3. Replace `readWasher()` / `readDryer()` with your sensor code (keep units: °C, g RMS, A).
4. Flash it. Serial monitor should print `sent laundromat/washer-01/telemetry {...}`.
5. On Render set `SIMULATE=0` and redeploy.

Before the hardware is ready you can test the real cloud path from your laptop:

```bash
pip install paho-mqtt
python tools/mqtt_simulator.py --host xxxx.s1.eu.hivemq.cloud --user esp32-gateway --password <pw>
```

**If the lab network blocks port 8883**, the ESP32 can POST over HTTPS instead:
`POST https://<app>/api/ingest/washer-01` with header `X-Ingest-Key: <INGEST_KEY from Render>` and body
`{"temp_c":45.1,"vib_g":0.31,"current_a":8.0}`.

## 6. Telegram alerts (optional)

1. In Telegram, talk to **@BotFather** → `/newbot` → copy the token.
2. Send any message to your new bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
3. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` on Render.

## 7. QR labels

Open `https://<app>/qr.html` and print. Each QR is a link to that machine's service page, so a
technician can scan it with the normal phone camera, or with **Scan machine QR** inside the app
(the camera only works over HTTPS, which Render provides).

## Things you need to know about the free setup

- **Render free web services sleep after 15 minutes without incoming traffic**, and take up to a minute
  to wake. While asleep, MQTT data is not received. Keep the dashboard open during a demo
  (it polls every few seconds, which keeps the service awake).
- **Render's free disk is wiped on every restart, redeploy or sleep**, so the default SQLite data
  (readings, alerts, service records, learned baselines) is lost. For a short demo that's OK – the
  baseline re-learns in ~5 minutes. To keep data, create a free Postgres database (e.g. Render
  Postgres or Neon; check their current free-tier limits) and set `DATABASE_URL`.
- The default "normal" values in `app/config.py` (45 °C, 0.3 g, 8 A) are placeholders used only until
  each machine learns its own baseline. Set `BASE_*` variables to your rigs' real values.
- The Predict tab shows **risk levels from anomaly trends**, not a "days until failure" forecast.
  That would need recorded failure data, which a lab rig won't have.
- Run with **one worker** (`--workers 1`), because the MQTT subscriber lives inside the web process.

## API (for testing with Postman / curl)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/overview` | Overall health, counts, 7-day trend, machine list |
| GET | `/api/machines/{id}` | Live values, baseline, last-30-min series |
| POST | `/api/machines/{id}/retrain` | Forget and re-learn the normal baseline |
| GET | `/api/predictions` | Risk per machine component |
| GET | `/api/alerts?status=open\|all\|resolved` | Alerts |
| POST | `/api/alerts/{id}/ack` | Acknowledge |
| GET/POST | `/api/service/{id}` | Service records (POST body: `work`, `technician`, `note`) |
| POST | `/api/ingest/{id}` | HTTP ingest (needs `X-Ingest-Key`) |
| POST | `/api/simulate/fault` | Demo only (`SIMULATE=1`): `{"machine_id":"washer-01","feature":"vib_g"}` |
| GET | `/api/health` | Uptime check |

## Tuning (environment variables)

`TRAIN_SAMPLES` (150), `ALERT_THRESHOLD` (0.6), `CRITICAL_THRESHOLD` (0.85),
`ALERT_CONSECUTIVE` (3 readings in a row before alerting), `ALERT_COOLDOWN_S` (600),
`MACHINES` (`washer-01:washer,dryer-01:dryer`), `TZ_OFFSET_MIN` (330 = IST).
