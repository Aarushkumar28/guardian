"""SQLite state and append-only hash chained audit; no risk calculations."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from threading import RLock
from typing import Any, TypeVar

T = TypeVar("T")


def canonical(value: object) -> str:
    """Stable finite JSON used for audit hashes and stored payloads."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class Store:
    """Single-process transactional SQLite owner; state is scoped to an app instance."""

    def __init__(self, path: Path) -> None:
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        self.connection.row_factory = sqlite3.Row
        self.lock = RLock()
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA foreign_keys=ON")
        for table in self.tables():
            self.connection.execute(
                f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, data TEXT NOT NULL)"
            )
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
                tick_index INTEGER NOT NULL, type TEXT NOT NULL, actor TEXT NOT NULL,
                rule_id TEXT NOT NULL, payload TEXT NOT NULL,
                prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
            CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_events
                BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END;
            CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_events
                BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END;
            CREATE TABLE IF NOT EXISTS stream_events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
                type TEXT NOT NULL, payload TEXT NOT NULL);
        """)
        self.connection.commit()

    @staticmethod
    def tables() -> tuple[str, ...]:
        return (
            "runs",
            "interventions",
            "orders",
            "paper_orders",
            "gate_decisions",
            "idempotency_keys",
            "settings_state",
        )

    def write(self, operation: Callable[[sqlite3.Connection], T]) -> T:
        """Run one committed operation, rolling back entirely on exception."""
        with self.lock:
            self.connection.execute("BEGIN IMMEDIATE")
            try:
                result = operation(self.connection)
                self.connection.commit()
                return result
            except BaseException:
                self.connection.rollback()
                raise

    def put(
        self,
        table: str,
        key: str,
        data: dict[str, Any],
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        if table not in self.tables():
            raise ValueError("unknown state table")

        def update(conn: sqlite3.Connection) -> None:
            conn.execute(
                f"INSERT INTO {table}(id,data) VALUES (?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                (key, canonical(data)),
            )

        if connection is None:
            self.write(update)
        else:
            update(connection)

    def get(self, table: str, key: str) -> dict[str, Any] | None:
        if table not in self.tables():
            raise ValueError("unknown state table")
        with self.lock:
            row = self.connection.execute(f"SELECT data FROM {table} WHERE id=?", (key,)).fetchone()
            if row is None:
                return None
            value: dict[str, Any] = json.loads(row["data"])
            return value

    def records(self, table: str) -> list[dict[str, Any]]:
        if table not in self.tables():
            raise ValueError("unknown state table")
        with self.lock:
            return [
                json.loads(row["data"])
                for row in self.connection.execute(f"SELECT data FROM {table} ORDER BY rowid")
            ]

    def audit(
        self,
        ts: str,
        kind: str,
        actor: str,
        rule: str,
        payload: dict[str, Any],
        tick: int,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        def append(conn: sqlite3.Connection) -> dict[str, Any]:
            previous = conn.execute(
                "SELECT hash FROM audit_events ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = previous["hash"] if previous else ""
            content = {
                "ts": ts,
                "tick_index": tick,
                "type": kind,
                "actor": actor,
                "rule_id": rule,
                "payload": payload,
                "prev_hash": prev_hash,
            }
            digest = hashlib.sha256(canonical(content).encode()).hexdigest()
            cursor = conn.execute(
                "INSERT INTO audit_events(ts,tick_index,type,actor,rule_id,payload,prev_hash,hash) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (ts, tick, kind, actor, rule, canonical(payload), prev_hash, digest),
            )
            return {"id": cursor.lastrowid, **content, "hash": digest, "simulated": True}

        return self.write(append) if connection is None else append(connection)

    def audits(
        self, after_id: int = 0, limit: int = 100, kind: str | None = None
    ) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.connection.execute(
                "SELECT * FROM audit_events WHERE id>? "
                "AND (? IS NULL OR type=?) ORDER BY id LIMIT ?",
                (after_id, kind, kind, limit),
            ).fetchall()
        return [
            {**dict(row), "payload": json.loads(row["payload"]), "simulated": True} for row in rows
        ]

    def verify(self) -> dict[str, Any]:
        with self.lock:
            rows = self.connection.execute("SELECT * FROM audit_events ORDER BY id").fetchall()
        previous = ""
        for row in rows:
            content = {
                k: row[k] for k in ("ts", "tick_index", "type", "actor", "rule_id", "prev_hash")
            }
            content["payload"] = json.loads(row["payload"])
            digest = hashlib.sha256(canonical(content).encode()).hexdigest()
            if row["prev_hash"] != previous or digest != row["hash"]:
                return {
                    "simulated": True,
                    "valid": False,
                    "count": len(rows),
                    "broken_at": row["id"],
                }
            previous = row["hash"]
        return {"simulated": True, "valid": True, "count": len(rows), "head_hash": previous}

    def event(
        self,
        ts: str,
        kind: str,
        payload: dict[str, Any],
        *,
        connection: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        def append(conn: sqlite3.Connection) -> dict[str, Any]:
            cursor = conn.execute(
                "INSERT INTO stream_events(ts,type,payload) VALUES (?,?,?)",
                (ts, kind, canonical(payload)),
            )
            return {
                "simulated": True,
                "seq": cursor.lastrowid,
                "ts": ts,
                "type": kind,
                "payload": payload,
            }

        return self.write(append) if connection is None else append(connection)

    def events(self, after: int) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.connection.execute(
                "SELECT * FROM stream_events WHERE seq>? ORDER BY seq", (after,)
            ).fetchall()
        return [
            {"simulated": True, **dict(row), "payload": json.loads(row["payload"])} for row in rows
        ]

    def close(self) -> None:
        self.connection.close()
