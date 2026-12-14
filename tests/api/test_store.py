"""Persistent state, append-only audit and transactional event sequencing."""

import sqlite3
from pathlib import Path

import pytest

from guardian_api.store import Store


def test_state_audit_and_events_survive_restart(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    store = Store(path)
    store.put("runs", "r1", {"simulated": True, "tick_index": 3})
    store.audit(
        "2026-01-01T00:00:00+00:00", "settings", "user", "settings.changed", {"kill": True}, 3
    )
    store.event("2026-01-01T00:00:00+00:00", "kill_switch", {"enabled": True})
    assert store.verify()["valid"]
    store.close()
    store = Store(path)
    assert store.get("runs", "r1")["tick_index"] == 3
    assert store.events(0)[0]["seq"] == 1
    assert store.events(1) == []
    assert store.verify()["count"] == 1
    store.close()


def test_audit_cannot_be_mutated_and_tampering_is_detected(tmp_path: Path) -> None:
    store = Store(tmp_path / "desk.db")
    store.audit("2026-01-01T00:00:00+00:00", "proposal", "system", "proposal.created", {"x": 1}, 0)
    for query in ("DELETE FROM audit_events", "UPDATE audit_events SET hash='bad'"):
        with pytest.raises(sqlite3.DatabaseError):
            store.write(lambda conn, query=query: conn.execute(query))
    assert store.verify()["valid"]
    store.write(lambda conn: conn.execute("DROP TRIGGER audit_no_update"))
    store.write(lambda conn: conn.execute("UPDATE audit_events SET payload='{}'"))
    assert not store.verify()["valid"]
    with pytest.raises(ValueError):
        store.put("arbitrary", "x", {})
    store.close()


def test_state_audit_and_event_roll_back_together(tmp_path: Path) -> None:
    store = Store(tmp_path / "atomic.db")

    def failed(conn: sqlite3.Connection) -> None:
        store.put("runs", "x", {"tick": 1}, connection=conn)
        store.audit("2026-01-01", "change", "user", "test", {}, 1, connection=conn)
        store.event("2026-01-01", "change", {}, connection=conn)
        raise ValueError("abort")

    with pytest.raises(ValueError):
        store.write(failed)
    assert store.get("runs", "x") is None
    assert store.events(0) == [] and store.audits() == []
    store.close()
