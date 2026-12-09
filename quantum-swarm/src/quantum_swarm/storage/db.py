"""SQLite connection helpers and the hash-chained audit log."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path

SCHEMA_VERSION = "1"
GENESIS_HASH = "0" * 64


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), isolation_level=None)  # autocommit; explicit BEGIN where needed
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db(conn: sqlite3.Connection, mode: str = "PAPER") -> None:
    sql = resources.files(__package__).joinpath("schema.sql").read_text()
    conn.executescript(sql)
    now = _now()
    conn.execute(
        "INSERT OR IGNORE INTO schema_meta(key, value) VALUES ('schema_version', ?)",
        (SCHEMA_VERSION,),
    )
    conn.execute(
        "INSERT OR IGNORE INTO system_state(id, mode, halted, kill_switch, updated_at) "
        "VALUES (1, ?, 0, 0, ?)",
        (mode, now),
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_hash(prev_hash: str, event_time: str, actor: str, event_type: str,
              subject_id: str | None, payload_json: str) -> str:
    material = "|".join([prev_hash, event_time, actor, event_type, subject_id or "", payload_json])
    return hashlib.sha256(material.encode()).hexdigest()


def append_audit(conn: sqlite3.Connection, actor: str, event_type: str,
                 payload: dict, subject_id: str | None = None) -> str:
    payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT row_hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
        prev = row["row_hash"] if row else GENESIS_HASH
        t = _now()
        h = _row_hash(prev, t, actor, event_type, subject_id, payload_json)
        conn.execute(
            "INSERT INTO audit_log(event_time, actor, event_type, subject_id, payload_json, prev_hash, row_hash) "
            "VALUES (?,?,?,?,?,?,?)",
            (t, actor, event_type, subject_id, payload_json, prev, h),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return h


def verify_audit_chain(conn: sqlite3.Connection) -> tuple[bool, int | None]:
    """Return (ok, first_bad_seq)."""
    prev = GENESIS_HASH
    for r in conn.execute("SELECT * FROM audit_log ORDER BY seq"):
        expected = _row_hash(prev, r["event_time"], r["actor"], r["event_type"],
                             r["subject_id"], r["payload_json"])
        if r["prev_hash"] != prev or r["row_hash"] != expected:
            return False, r["seq"]
        prev = r["row_hash"]
    return True, None
