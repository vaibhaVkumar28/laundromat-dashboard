"""Core logic: store readings, score them, raise alerts, and build what the dashboard shows."""
import json
import threading
import time
import urllib.parse
import urllib.request
from collections import deque

import numpy as np

from . import config
from .db import DB
from .ml import FEATURES, MachineModel

UNITS = {"temp_c": "°C", "vib_g": "g", "current_a": "A"}
LABELS = {"temp_c": "Temperature", "vib_g": "Vibration", "current_a": "Motor current"}
COMPONENT = {
    "temp_c": {"dryer": "Heater / thermostat", "washer": "Water heater", "": "Heating"},
    "vib_g": {"": "Drum bearing / balance"},
    "current_a": {"": "Motor / drive belt"},
}
ACTION = {
    "temp_c": "Check heater element and thermostat; clean the lint duct.",
    "vib_g": "Check drum balance, mounts and bearing.",
    "current_a": "Check motor load, drive-belt tension and wiring.",
}


def _component(feature, mtype):
    c = COMPONENT[feature]
    return c.get(mtype, c.get(""))


class Engine:
    def __init__(self):
        self.db = DB()
        self.machines = dict(config.MACHINES)  # id -> type
        self.models = {}
        self.latest = {}  # id -> dict
        self.recent = {}  # id -> deque of bools (score >= threshold)
        self.normal_streak = {}
        self.last_alert = {}  # (id, cause) -> ts
        self.inserts = 0
        self.lock = threading.Lock()
        for mid in self.machines:
            self._ensure(mid)
        self._train_from_history()

    # ---------- ingest ----------
    def _ensure(self, mid):
        if mid not in self.models:
            self.machines.setdefault(mid, "")
            self.models[mid] = MachineModel(mid)
            self.recent[mid] = deque(maxlen=config.ALERT_CONSECUTIVE)
            self.normal_streak[mid] = 0

    def _train_from_history(self):
        for mid, model in self.models.items():
            rows = self.db.q(
                "SELECT temp_c, vib_g, current_a FROM readings WHERE machine_id=? AND score < ? "
                "ORDER BY ts DESC LIMIT 2000",
                (mid, config.ALERT_THRESHOLD), fetch=True)
            model.fit_from([[r["temp_c"], r["vib_g"], r["current_a"]] for r in rows])

    def process(self, mid, data, ts=None):
        """data: dict with temp_c, vib_g, current_a (numbers). Returns stored reading."""
        mid = str(mid)[:40]
        x = [float(data[f]) for f in FEATURES]
        if not all(np.isfinite(x)):
            raise ValueError("non-finite value")
        ts = ts or time.time()
        with self.lock:
            self._ensure(mid)
            model = self.models[mid]
            s, cause, z = model.score(x)
            if not model.trained and s < config.ALERT_THRESHOLD:
                model.add_training(x)
            self.db.q("INSERT INTO readings (machine_id, ts, temp_c, vib_g, current_a, score) VALUES (?,?,?,?,?,?)",
                      (mid, ts, x[0], x[1], x[2], s))
            day = int((ts + config.TZ_OFFSET_MIN * 60) // 86400)
            self.db.q("INSERT INTO daily (machine_id, day, n, score_sum) VALUES (?,?,1,?) "
                      "ON CONFLICT (machine_id, day) DO UPDATE SET n = daily.n + 1, score_sum = daily.score_sum + excluded.score_sum",
                      (mid, day, s))
            reading = {"machine_id": mid, "ts": ts, **dict(zip(FEATURES, x)), "score": s, "cause": cause, "z": z}
            self.latest[mid] = reading
            self._alert_logic(mid, s, cause, x)
            self.inserts += 1
            if self.inserts % 2000 == 0:
                self.db.q("DELETE FROM readings WHERE ts < ?", (time.time() - config.RETENTION_DAYS * 86400,))
        return reading

    def _alert_logic(self, mid, s, cause, x):
        bad = s >= config.ALERT_THRESHOLD
        self.recent[mid].append(bad)
        if bad:
            self.normal_streak[mid] = 0
        else:
            self.normal_streak[mid] += 1
            if self.normal_streak[mid] == config.RESOLVE_AFTER_NORMAL:
                self.db.q("UPDATE alerts SET status='resolved', status_ts=? WHERE machine_id=? AND status!='resolved'",
                          (time.time(), mid))
        if len(self.recent[mid]) < config.ALERT_CONSECUTIVE or not all(self.recent[mid]):
            return
        now = time.time()
        if now - self.last_alert.get((mid, cause), 0) < config.ALERT_COOLDOWN_S:
            return
        self.last_alert[(mid, cause)] = now
        sev = "critical" if s >= config.CRITICAL_THRESHOLD else "warning"
        i = FEATURES.index(cause)
        base = self.models[mid].mean[i]
        direction = "high" if x[i] > base else "low"
        msg = (f"{LABELS[cause]} {direction}: {x[i]:.2f} {UNITS[cause]} "
               f"(normal ~{base:.2f} {UNITS[cause]}), anomaly score {s:.2f}")
        self.db.q("INSERT INTO alerts (machine_id, ts, severity, cause, message, score, status) VALUES (?,?,?,?,?,?,'open')",
                  (mid, now, sev, cause, msg, s))
        threading.Thread(target=self._notify, args=(mid, sev, msg), daemon=True).start()

    def _notify(self, mid, sev, msg):
        if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
            return
        text = f"[{sev.upper()}] {mid}\n{msg}"
        url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
        body = urllib.parse.urlencode({"chat_id": config.TELEGRAM_CHAT_ID, "text": text}).encode()
        try:
            urllib.request.urlopen(url, data=body, timeout=10)
        except Exception as e:  # never let a notification failure break ingestion
            print("telegram send failed:", e)

    # ---------- views ----------
    def _health(self, mid, window_s=120, last_n=10):
        """Health from the average anomaly score of the last `last_n` readings (within window_s)."""
        rows = self.db.q("SELECT AVG(score) AS a FROM (SELECT score FROM readings WHERE machine_id=? AND ts > ? "
                         "ORDER BY ts DESC LIMIT ?) t",
                         (mid, time.time() - window_s, last_n), fetch=True)
        avg = rows[0]["a"] if rows and rows[0]["a"] is not None else None
        return None if avg is None else self._score_to_health(avg)

    @staticmethod
    def _score_to_health(avg_score):
        # 0.0-0.3 counts as fully healthy; 1.0 -> 0
        return int(round(100 * (1 - max(0.0, avg_score - 0.3) / 0.7)))

    def _machine_summary(self, mid):
        latest = self.latest.get(mid)
        open_alerts = self.db.q("SELECT severity FROM alerts WHERE machine_id=? AND status='open'", (mid,), fetch=True)
        health = self._health(mid)
        if not latest or time.time() - latest["ts"] > config.OFFLINE_AFTER_S:
            status, summary = "offline", "No data in the last minute"
        elif latest["score"] >= config.CRITICAL_THRESHOLD or any(a["severity"] == "critical" for a in open_alerts):
            status, summary = "critical", f"{LABELS[latest['cause']]} far from normal"
        elif latest["score"] >= config.ALERT_THRESHOLD or open_alerts or (health is not None and health < 80):
            status, summary = "attention", f"{LABELS[latest['cause']]} above baseline" if latest["z"][latest["cause"]] > 0 else f"{LABELS[latest['cause']]} below baseline"
        else:
            status, summary = "healthy", "All readings normal"
        model = self.models[mid]
        if not model.trained:
            summary += f" · learning baseline {int(model.progress * 100)}%"
        return {"id": mid, "type": self.machines.get(mid, ""), "status": status, "health": health,
                "score": latest["score"] if latest else None, "summary": summary,
                "last_seen": latest["ts"] if latest else None, "open_alerts": len(open_alerts)}

    def overview(self):
        machines = [self._machine_summary(m) for m in sorted(self.machines)]
        healths = [m["health"] for m in machines if m["health"] is not None and m["status"] != "offline"]
        counts = {k: sum(1 for m in machines if m["status"] == k) for k in ("healthy", "attention", "critical", "offline")}
        today = int((time.time() + config.TZ_OFFSET_MIN * 60) // 86400)
        rows = self.db.q("SELECT day, SUM(score_sum) AS s, SUM(n) AS n FROM daily WHERE day > ? GROUP BY day ORDER BY day",
                         (today - 7,), fetch=True)
        trend = [{"day": r["day"], "health": self._score_to_health(r["s"] / r["n"])} for r in rows if r["n"]]
        return {"updated": time.time(), "overall_health": int(round(sum(healths) / len(healths))) if healths else None,
                "counts": counts, "trend": trend, "today": today, "machines": machines}

    def machine_detail(self, mid, minutes=30):
        if mid not in self.machines:
            return None
        since = time.time() - minutes * 60
        rows = self.db.q("SELECT ts, temp_c, vib_g, current_a, score FROM readings WHERE machine_id=? AND ts > ? ORDER BY ts",
                         (mid, since), fetch=True)
        step = max(1, len(rows) // 150)
        rows = rows[::step]
        model = self.models[mid]
        latest = self.latest.get(mid)
        return {**self._machine_summary(mid),
                "latest": {k: latest[k] for k in ("ts", *FEATURES, "score")} if latest else None,
                "baseline": model.baseline(), "trained": model.trained, "training_progress": model.progress,
                "threshold": config.ALERT_THRESHOLD,
                "series": {k: [r[k] for r in rows] for k in ("ts", *FEATURES, "score")}}

    def predictions(self):
        now = time.time()
        items = []
        for mid, mtype in sorted(self.machines.items()):
            model = self.models[mid]
            rows = self.db.q("SELECT AVG(temp_c) AS temp_c, AVG(vib_g) AS vib_g, AVG(current_a) AS current_a, COUNT(*) AS n "
                             "FROM readings WHERE machine_id=? AND ts > ?", (mid, now - 3600), fetch=True)
            r = rows[0] if rows else None
            if not r or not r["n"]:
                continue
            alerts = self.db.q("SELECT cause, COUNT(*) AS c FROM alerts WHERE machine_id=? AND ts > ? GROUP BY cause",
                               (mid, now - 86400), fetch=True)
            acount = {a["cause"]: a["c"] for a in alerts}
            for i, f in enumerate(FEATURES):
                mean, std = float(model.mean[i]), float(model.std[i])
                zt = (r[f] - mean) / std
                n_al = acount.get(f, 0)
                risk_val = max(abs(zt) / 3.0, n_al / 2.0)
                risk = "high" if risk_val >= 1 else "medium" if risk_val >= 0.5 else "low"
                direction = "above" if zt > 0 else "below"
                signal = (f"{LABELS[f]} averaging {r[f]:.2f} {UNITS[f]} over the last hour, "
                          f"{abs(zt):.1f}σ {direction} normal ({mean:.2f} {UNITS[f]})")
                if n_al:
                    signal += f"; {n_al} alert{'s' if n_al > 1 else ''} in 24 h"
                items.append({"machine_id": mid, "component": _component(f, mtype), "feature": f,
                              "risk": risk, "risk_value": round(risk_val, 2), "signal": signal,
                              "action": ACTION[f] if risk != "low" else "No action needed.",
                              "baseline_learned": model.trained})
        items.sort(key=lambda it: -it["risk_value"])
        counts = {k: sum(1 for it in items if it["risk"] == k) for k in ("high", "medium", "low")}
        return {"counts": counts, "items": items}

    def alerts(self, status="open"):
        if status == "open":
            where, args = "status != 'resolved'", ()
        elif status == "resolved":
            where, args = "status = 'resolved'", ()
        else:
            where, args = "1=1", ()
        return self.db.q(f"SELECT * FROM alerts WHERE {where} ORDER BY ts DESC LIMIT 100", args, fetch=True)

    def ack_alert(self, alert_id):
        self.db.q("UPDATE alerts SET status='acknowledged', status_ts=? WHERE id=? AND status='open'", (time.time(), alert_id))

    def service_records(self, mid):
        return self.db.q("SELECT * FROM service WHERE machine_id=? ORDER BY ts DESC LIMIT 50", (mid,), fetch=True)

    def add_service(self, mid, work, technician, note):
        self.db.q("INSERT INTO service (machine_id, ts, work, technician, note) VALUES (?,?,?,?,?)",
                  (mid, time.time(), work, technician, note))

    def retrain(self, mid):
        with self.lock:
            self.models[mid].reset()
