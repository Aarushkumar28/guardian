"""Durable ledgers for the local historical paper account."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from guardian_api.strategy_registry import definitions

INITIAL_CAPITAL = 50_000
ACCOUNT_ID = "historical-paper"
MODE = "historical_paper_replay"
LIVE_MODE = "live_paper"
STEP = 300


def dump(value: object) -> str:
    return json.dumps(value, separators=(",", ":"), allow_nan=False)


class PaperStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS paper_definitions (
                    id TEXT NOT NULL, version TEXT NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY(id, version)
                );
                CREATE TABLE IF NOT EXISTS paper_accounts (
                    id TEXT PRIMARY KEY, initial REAL NOT NULL CHECK(initial > 0),
                    unallocated REAL NOT NULL CHECK(unallocated >= 0), session_id TEXT
                );
                CREATE TABLE IF NOT EXISTS custom_drafts (
                    id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES paper_accounts(id),
                    body TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS paper_sessions (
                    id TEXT PRIMARY KEY, start INTEGER NOT NULL, end INTEGER NOT NULL,
                    cursor INTEGER NOT NULL CHECK(cursor >= start AND cursor <= end),
                    status TEXT NOT NULL
                        CHECK(status IN ('paused','playing','completed','archived')),
                    speed INTEGER NOT NULL CHECK(speed BETWEEN 1 AND 60), datasets TEXT NOT NULL,
                    contracts TEXT NOT NULL, market TEXT, last_error TEXT
                );
                CREATE TABLE IF NOT EXISTS paper_subscriptions (
                    id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, account_id TEXT NOT NULL
                        REFERENCES paper_accounts(id),
                    strategy_id TEXT NOT NULL, version TEXT NOT NULL, config TEXT NOT NULL,
                    initial REAL NOT NULL CHECK(initial > 0), created_at TEXT NOT NULL,
                    FOREIGN KEY(strategy_id,version) REFERENCES paper_definitions(id,version)
                );
                CREATE TABLE IF NOT EXISTS paper_instances (
                    id TEXT PRIMARY KEY, subscription_id TEXT NOT NULL UNIQUE
                        REFERENCES paper_subscriptions(id),
                    session_id TEXT REFERENCES paper_sessions(id),
                    status TEXT NOT NULL CHECK(
                        status IN ('subscribed','running','paused','stopping','stopped')
                    ),
                    released INTEGER NOT NULL DEFAULT 0 CHECK(released IN (0,1)),
                    checkpoint TEXT NOT NULL, latest TEXT, latest_signal TEXT,
                    last_evaluated INTEGER
                );
                CREATE INDEX IF NOT EXISTS paper_instances_session ON paper_instances(session_id);
                CREATE TABLE IF NOT EXISTS paper_lifecycle (
                    seq INTEGER PRIMARY KEY,
                    instance_id TEXT NOT NULL REFERENCES paper_instances(id),
                    ts INTEGER, action TEXT NOT NULL, status TEXT NOT NULL, policy TEXT
                );
                CREATE TABLE IF NOT EXISTS paper_orders (
                    instance_id TEXT NOT NULL REFERENCES paper_instances(id),
                    order_id INTEGER NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY(instance_id,order_id)
                );
                CREATE TABLE IF NOT EXISTS paper_signals (
                    instance_id TEXT NOT NULL REFERENCES paper_instances(id),
                    order_id INTEGER NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY(instance_id,order_id)
                );
                CREATE TABLE IF NOT EXISTS paper_fills (
                    instance_id TEXT NOT NULL, order_id INTEGER NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY(instance_id,order_id),
                    FOREIGN KEY(instance_id,order_id) REFERENCES paper_orders(instance_id,order_id)
                );
                CREATE TABLE IF NOT EXISTS paper_marks (
                    instance_id TEXT NOT NULL REFERENCES paper_instances(id),
                    ts INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(instance_id,ts)
                );
                CREATE TABLE IF NOT EXISTS paper_account_marks (
                    session_id TEXT NOT NULL REFERENCES paper_sessions(id),
                    ts INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(session_id,ts)
                );
                CREATE TABLE IF NOT EXISTS paper_manual_positions (
                    symbol TEXT PRIMARY KEY, contracts INTEGER NOT NULL CHECK(contracts > 0),
                    entry_price REAL NOT NULL, reserved REAL NOT NULL CHECK(reserved > 0)
                );
                CREATE TABLE IF NOT EXISTS paper_manual_fills (
                    request_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES paper_sessions(id),
                    realized REAL NOT NULL, fee REAL NOT NULL, slippage REAL NOT NULL,
                    body TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS paper_webhook_events (
                    instance_id TEXT NOT NULL REFERENCES paper_instances(id),
                    signal_key TEXT NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY(instance_id,signal_key)
                );
                CREATE TABLE IF NOT EXISTS paper_live_feed (
                    session_id TEXT PRIMARY KEY REFERENCES paper_sessions(id),
                    state TEXT NOT NULL, boundary INTEGER, gap_ts INTEGER
                );
                CREATE TABLE IF NOT EXISTS paper_live_candles (
                    session_id TEXT NOT NULL REFERENCES paper_sessions(id),
                    symbol TEXT NOT NULL, ts INTEGER NOT NULL, received_at INTEGER NOT NULL,
                    body TEXT NOT NULL, PRIMARY KEY(session_id,symbol,ts)
                );
            """)
            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(paper_sessions)")}
            if "execution_mode" not in columns:
                db.execute(
                    "ALTER TABLE paper_sessions ADD COLUMN execution_mode TEXT NOT NULL "
                    "DEFAULT 'historical_paper_replay'"
                )
            db.executemany(
                "INSERT OR IGNORE INTO paper_definitions VALUES (?,?,?)",
                ((d["strategy_id"], d["strategy_version"], dump(d)) for d in definitions()),
            )
            db.execute(
                "INSERT OR IGNORE INTO paper_accounts VALUES (?,?,?,NULL)",
                (ACCOUNT_ID, INITIAL_CAPITAL, INITIAL_CAPITAL),
            )

    @contextmanager
    def open(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        # DB presence alone does not imply another thread has finished initialization.
        if not self.path.is_file():
            self.initialize()
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            else:
                db.execute("BEGIN")
            yield db
