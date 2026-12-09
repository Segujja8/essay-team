import sqlite3
from uuid import uuid4

import pytest

from quantum_swarm.storage.db import append_audit, connect, init_db, verify_audit_chain

NOW = "2026-12-09T14:00:00+00:00"


@pytest.fixture
def conn():
    c = connect()
    init_db(c)
    return c


def _seed(conn, originating="A12"):
    run, trade = str(uuid4()), str(uuid4())
    conn.execute("INSERT INTO instruments(instrument_id,symbol,market,currency) VALUES ('ETF:SPY','SPY','ETF','USD')")
    conn.execute("INSERT INTO strategies VALUES ('trend','1.0.0','trend','{}',?, 'abc','VALIDATED','[]',?,NULL,NULL)",
                 ("0" * 64, NOW))
    conn.execute("INSERT INTO pipeline_runs VALUES (?, 'PAPER', ?, NULL, 'RUNNING', ?, 'abc')", (run, NOW, "0" * 64))
    conn.execute("INSERT INTO trade_proposals VALUES (?,?,'ETF:SPY','trend','1.0.0','LONG',?,'DRAFT','{}',?)",
                 (trade, run, originating, NOW))
    return trade


def _risk(conn, trade, verdict):
    rid = str(uuid4())
    conn.execute("INSERT INTO risk_decisions VALUES (?,?,?,'1','5',?,'{}','[]',?)", (rid, trade, verdict, "0" * 64, NOW))
    return rid


def test_schema_initialises_idempotently(conn):
    init_db(conn)
    assert conn.execute("SELECT mode, halted FROM system_state").fetchone()["halted"] == 0


def test_self_approval_blocked_by_db(conn):
    trade = _seed(conn, originating="A22")
    rid = _risk(conn, trade, "APPROVED")
    with pytest.raises(sqlite3.IntegrityError, match="self-approval"):
        conn.execute("INSERT INTO trade_decisions VALUES (?,?,?,'APPROVE','A22',2,'{}',?)", (str(uuid4()), trade, rid, NOW))


def test_approve_requires_risk_approval_in_db(conn):
    trade = _seed(conn)
    rid = _risk(conn, trade, "VETOED")
    with pytest.raises(sqlite3.IntegrityError, match="risk engine"):
        conn.execute("INSERT INTO trade_decisions VALUES (?,?,?,'APPROVE','A22',2,'{}',?)", (str(uuid4()), trade, rid, NOW))
    conn.execute("INSERT INTO trade_decisions VALUES (?,?,?,'REJECT','A22',2,'{}',?)", (str(uuid4()), trade, rid, NOW))


def test_duplicate_idempotency_key_rejected(conn):
    _seed(conn)
    sql = ("INSERT INTO orders(order_id,idempotency_key,position_id,instrument_id,side,order_type,quantity,"
           "broker,status,mode,created_at,updated_at) VALUES (?, 'k1', 'p1', 'ETF:SPY','SELL','MARKET','1','paper',"
           "'PENDING','PAPER',?,?)")
    conn.execute(sql, (str(uuid4()), NOW, NOW))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, (str(uuid4()), NOW, NOW))


def test_order_needs_decision_or_position(conn):
    _seed(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO orders(order_id,idempotency_key,instrument_id,side,order_type,quantity,broker,"
                     "status,mode,created_at,updated_at) VALUES ('o','k','ETF:SPY','BUY','MARKET','1','paper',"
                     "'PENDING','PAPER',?,?)", (NOW, NOW))


def test_active_strategy_needs_human_approval(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO strategies VALUES ('x','1','trend','{}','h','g','ACTIVE','[]',?,NULL,NULL)", (NOW,))


def test_agents_cannot_change_limits(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO limit_change_requests VALUES ('r','h','d','why','A25',?,NULL,NULL,'PENDING')", (NOW,))
    conn.execute("INSERT INTO limit_change_requests VALUES ('r2','h','d','why','operator',?,NULL,NULL,'PENDING')", (NOW,))


def test_audit_log_chain_and_immutability(conn):
    for i in range(3):
        append_audit(conn, "system", "TEST", {"i": i})
    assert verify_audit_chain(conn) == (True, None)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE audit_log SET payload_json='{}' WHERE seq=2")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM audit_log")


def test_audit_tamper_detected_if_triggers_bypassed(conn):
    for i in range(3):
        append_audit(conn, "system", "TEST", {"i": i})
    conn.execute("DROP TRIGGER trg_audit_no_update")  # simulate someone with raw DB access
    conn.execute("UPDATE audit_log SET payload_json='{\"i\":99}' WHERE seq=2")
    assert verify_audit_chain(conn) == (False, 2)
