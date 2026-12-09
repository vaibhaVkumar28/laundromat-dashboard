"""Per-machine anomaly detection.

Each machine first collects TRAIN_SAMPLES normal readings, then an Isolation Forest is
fitted on [temp_c, vib_g, current_a]. Until then a z-score against DEFAULT_BASELINE is used.

Score is 0..1. It is scaled so that the 99.5th percentile of the training data lands on
ALERT_THRESHOLD (0.6), i.e. roughly 1 in 200 normal readings would cross it. The engine also
requires ALERT_CONSECUTIVE readings in a row above the threshold before raising an alert.
"""
import threading

import numpy as np
from sklearn.ensemble import IsolationForest

from . import config

FEATURES = ["temp_c", "vib_g", "current_a"]


class MachineModel:
    def __init__(self, machine_id):
        self.machine_id = machine_id
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.buf = []
        self.model = None
        self.mean = np.array([config.DEFAULT_BASELINE[f][0] for f in FEATURES])
        self.std = np.array([config.DEFAULT_BASELINE[f][1] for f in FEATURES])
        self.p50 = None
        self.p995 = None

    @property
    def trained(self):
        return self.model is not None

    @property
    def progress(self):
        return 1.0 if self.trained else len(self.buf) / config.TRAIN_SAMPLES

    def add_training(self, x):
        with self.lock:
            if self.trained:
                return
            self.buf.append(list(x))
            if len(self.buf) >= config.TRAIN_SAMPLES:
                self._fit(np.array(self.buf, dtype=float))
                self.buf = []

    def fit_from(self, rows):
        """rows: iterable of [temp, vib, current] from history (used at startup)."""
        X = np.array(rows, dtype=float)
        if len(X) >= config.TRAIN_SAMPLES:
            with self.lock:
                self._fit(X)

    def _fit(self, X):
        self.mean = X.mean(axis=0)
        # floor the std so a perfectly steady sensor doesn't make every tiny change "infinite"
        self.std = np.maximum(X.std(axis=0), 0.02 * np.abs(self.mean) + 1e-3)
        m = IsolationForest(n_estimators=100, contamination="auto", random_state=42)
        m.fit(X)
        raw = -m.score_samples(X)
        self.p50 = float(np.percentile(raw, 50))
        self.p995 = float(np.percentile(raw, 99.5))
        if self.p995 - self.p50 < 1e-6:
            self.p995 = self.p50 + 1e-3
        self.model = m

    def score(self, x):
        """Returns (score 0..1, cause feature, z-scores dict)."""
        x = np.array(x, dtype=float)
        z = (x - self.mean) / self.std
        z_score = float(np.max(np.abs(z))) / 6.0  # |z| = 3.6 -> 0.6
        s = z_score
        if self.trained:
            raw = float(-self.model.score_samples(x.reshape(1, -1))[0])
            s_if = config.ALERT_THRESHOLD * (raw - self.p50) / (self.p995 - self.p50)
            s = max(s_if, z_score)
        s = float(min(1.0, max(0.0, s)))
        cause = FEATURES[int(np.argmax(np.abs(z)))]
        return s, cause, {f: float(v) for f, v in zip(FEATURES, z)}

    def baseline(self):
        return {f: {"mean": float(m), "std": float(s)} for f, m, s in zip(FEATURES, self.mean, self.std)}
