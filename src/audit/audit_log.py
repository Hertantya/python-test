from __future__ import annotations
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone


SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    event_type TEXT NOT NULL,
    trigger_desc TEXT NOT NULL,
    data_json TEXT NOT NULL,
    retention_years INTEGER NOT NULL
);

CREATE TRIGGER IF NOT EXISTS audit_log_no_update
BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only: UPDATE is not permitted');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only: DELETE is not permitted');
END;
"""


class AuditLog:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        with self._connect() as con:
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def log_event(self, event_type: str, trigger: str, data: dict, retention_years: int) -> int:
        ts = datetime.now(timezone.utc).isoformat()
        with self._connect() as con:
            cur = con.execute(
                "INSERT INTO audit_log (ts, event_type, trigger_desc, data_json, retention_years) "
                "VALUES (?, ?, ?, ?, ?)",
                (ts, event_type, trigger, json.dumps(data, sort_keys=True), retention_years),
            )
            if cur.lastrowid is None:
                raise RuntimeError("INSERT into audit_log did not return a row id")
            return cur.lastrowid

    def all_events(self) -> list[dict]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT id, ts, event_type, trigger_desc, data_json, retention_years FROM audit_log ORDER BY id"
            ).fetchall()
        return [
            {
                "id": r[0], "ts": r[1], "event_type": r[2],
                "trigger": r[3], "data": json.loads(r[4]), "retention_years": r[5],
            }
            for r in rows
        ]
