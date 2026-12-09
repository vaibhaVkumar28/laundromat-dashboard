"""Tiny storage layer that works with SQLite (default) or PostgreSQL (DATABASE_URL)."""
import sqlite3
import threading

from . import config

_lock = threading.Lock()


class DB:
    def __init__(self):
        self.pg = config.DATABASE_URL.startswith(("postgres://", "postgresql://"))
        if self.pg:
            import psycopg  # only needed when DATABASE_URL is set

            self.conn = psycopg.connect(config.DATABASE_URL, autocommit=True)
        else:
            self.conn = sqlite3.connect(config.SQLITE_PATH, check_same_thread=False)
            self.conn.execute("PRAGMA journal_mode=WAL")
        self._init()

    def q(self, sql, args=(), fetch=False):
        if self.pg:
            sql = sql.replace("?", "%s")
        with _lock:
            cur = self.conn.cursor()
            cur.execute(sql, args)
            rows = None
            if fetch:
                cols = [d[0] for d in cur.description]
                rows = [dict(zip(cols, r)) for r in cur.fetchall()]
            if not self.pg:
                self.conn.commit()
            return rows

    def _init(self):
        idcol = "BIGSERIAL PRIMARY KEY" if self.pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
        f = "DOUBLE PRECISION"
        for sql in [
            f"""CREATE TABLE IF NOT EXISTS readings (
                id {idcol}, machine_id TEXT NOT NULL, ts {f} NOT NULL,
                temp_c {f}, vib_g {f}, current_a {f}, score {f})""",
            "CREATE INDEX IF NOT EXISTS idx_readings_m_ts ON readings (machine_id, ts)",
            f"""CREATE TABLE IF NOT EXISTS daily (
                machine_id TEXT NOT NULL, day INTEGER NOT NULL, n INTEGER NOT NULL,
                score_sum {f} NOT NULL, PRIMARY KEY (machine_id, day))""",
            f"""CREATE TABLE IF NOT EXISTS alerts (
                id {idcol}, machine_id TEXT NOT NULL, ts {f} NOT NULL, severity TEXT NOT NULL,
                cause TEXT NOT NULL, message TEXT NOT NULL, score {f},
                status TEXT NOT NULL DEFAULT 'open', status_ts {f})""",
            f"""CREATE TABLE IF NOT EXISTS service (
                id {idcol}, machine_id TEXT NOT NULL, ts {f} NOT NULL,
                work TEXT NOT NULL, technician TEXT, note TEXT)""",
        ]:
            self.q(sql)
