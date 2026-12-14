"""Transactional historical and live paper sessions on the same ledger."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from guardian_api.backtest import Account, Execution, ExecutionConfig, StrategyRule
from guardian_api.custom_store import saved_custom, saved_rule
from guardian_api.desk import DeskError
from guardian_api.market_data import Candle, Contract, HistoryWindow, MarketStore
from guardian_api.market_event import ClosedMarketEvent
from guardian_api.marketplace import backtestable, verified_dataset
from guardian_api.paper_storage import ACCOUNT_ID, LIVE_MODE, MODE, STEP, PaperStore, dump

SYMBOLS = ("BTCUSD", "ETHUSD")
LIVE_END = 253402300500  # Aligned internal bound in UTC year 9999. Live API exposes no end.
LIVE_SIGNAL_MAX_AGE = 60
INSTANCE_QUERY = """
    SELECT i.*, s.strategy_id, s.version, s.config, s.initial, s.created_at, s.account_id,
           d.body AS definition, p.execution_mode,
           (SELECT action FROM paper_lifecycle l WHERE l.instance_id=i.id
            ORDER BY l.seq DESC LIMIT 1) AS last_action
    FROM paper_instances i JOIN paper_subscriptions s ON s.id=i.subscription_id
    JOIN paper_definitions d ON d.id=s.strategy_id AND d.version=s.version
    LEFT JOIN paper_sessions p ON p.id=i.session_id
"""


def current_session(db: sqlite3.Connection) -> sqlite3.Row | None:
    row: sqlite3.Row | None = db.execute(
        """SELECT p.* FROM paper_accounts a JOIN paper_sessions p ON p.id=a.session_id
           WHERE a.id=?""",
        (ACCOUNT_ID,),
    ).fetchone()
    return row


def session_view(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "simulated": True,
        "execution_mode": row["execution_mode"],
        "id": row["id"],
        "start": row["start"],
        "end": None if row["execution_mode"] == LIVE_MODE else row["end"],
        "cursor": row["cursor"],
        "status": row["status"],
        "speed": row["speed"],
        "datasets": json.loads(row["datasets"]),
        "market": json.loads(row["market"]) if row["market"] else None,
        "instrument_ids": list(json.loads(row["datasets"])),
        "last_error": row["last_error"],
    }


def instance_rows(db: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(db.execute(INSTANCE_QUERY + " ORDER BY s.rowid"))


def instance_row(db: sqlite3.Connection, subscription_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = db.execute(
        INSTANCE_QUERY + " WHERE s.id=?", (subscription_id,)
    ).fetchone()
    if row is None:
        raise DeskError(404, "subscription_not_found")
    return row


def instance_view(row: sqlite3.Row) -> dict[str, Any]:
    spec = json.loads(row["definition"])
    return {
        "simulated": True,
        "execution_mode": row["execution_mode"] or MODE,
        "id": row["subscription_id"],
        "subscription_id": row["subscription_id"],
        "strategy_instance_id": row["id"],
        "strategy_id": row["strategy_id"],
        "strategy_version": row["version"],
        "name": spec["name"],
        "source_type": spec["source_type"],
        "instrument": spec["instrument"],
        "allocated_capital": row["initial"],
        "configuration_version": 1,
        "config": json.loads(row["config"]),
        "status": row["status"],
        "session_id": row["session_id"],
        "released": bool(row["released"]),
        "last_action": row["last_action"],
        "created_at": row["created_at"],
        "account_id": row["account_id"],
        "latest": json.loads(row["latest"]) if row["latest"] else None,
        "latest_signal": json.loads(row["latest_signal"]) if row["latest_signal"] else None,
        "last_evaluated": row["last_evaluated"],
    }


def log_lifecycle(
    db: sqlite3.Connection,
    key: str,
    ts: int | None,
    action: str,
    status: str,
    policy: str | None = None,
) -> None:
    db.execute(
        """INSERT INTO paper_lifecycle(instance_id,ts,action,status,policy) VALUES (?,?,?,?,?)""",
        (key, ts, action, status, policy),
    )


def account_view(db: sqlite3.Connection) -> dict[str, Any]:
    account = db.execute("SELECT * FROM paper_accounts WHERE id=?", (ACCOUNT_ID,)).fetchone()
    session = current_session(db)
    allocated = strategy_equity = realized = unrealized = fees = slippage = 0.0
    positions = []
    active = 0
    for row in instance_rows(db):
        state = json.loads(row["checkpoint"])["account"]
        active += row["status"] in ("running", "paused", "stopping")
        realized += state["realized"]
        fees += state["fees"]
        slippage += state["slippage"]
        if row["released"]:
            continue
        allocated += row["initial"]
        mark = json.loads(row["latest"]) if row["latest"] else None
        if mark:
            unrealized += mark["unrealized_pnl"]
            strategy_equity += mark["equity"]
            if mark["contracts"]:
                positions.append(
                    {
                        "strategy_instance_id": row["id"],
                        "subscription_id": row["subscription_id"],
                        "strategy_id": row["strategy_id"],
                        "strategy_version": row["version"],
                        "name": json.loads(row["definition"])["name"],
                        "instrument": json.loads(row["definition"])["instrument"],
                        "contracts": mark["contracts"],
                        "notional": mark["exposure_notional"],
                        "mark": mark["close"],
                        "unrealized_pnl": mark["unrealized_pnl"],
                        "entry_price": mark["entry_price"],
                        "ts": mark["ts"],
                    }
                )
        else:
            strategy_equity += state["cash"]
    initial, unallocated = account["initial"], account["unallocated"]
    manual_realized, manual_fees, manual_slippage = db.execute(
        "SELECT TOTAL(realized),TOTAL(fee),TOTAL(slippage) FROM paper_manual_fills"
    ).fetchone()
    realized += manual_realized
    fees += manual_fees
    slippage += manual_slippage
    manual_reserved = manual_unrealized = 0.0
    if session and session["market"]:
        market = json.loads(session["market"])
        contracts = json.loads(session["contracts"])
        for row in db.execute("SELECT * FROM paper_manual_positions ORDER BY symbol"):
            symbol = row["symbol"]
            close = market[symbol]["close"]
            units = row["contracts"] * contracts[symbol]["multiplier"]
            pnl = units * (close - row["entry_price"])
            manual_reserved += row["reserved"]
            manual_unrealized += pnl
            positions.append(
                {
                    "strategy_instance_id": f"MANUAL:{symbol}",
                    "strategy_id": "MANUAL",
                    "name": "Manual paper trade",
                    "source_type": "MANUAL",
                    "suggest_only": True,
                    "instrument": symbol,
                    "contracts": row["contracts"],
                    "notional": units * close,
                    "mark": close,
                    "unrealized_pnl": pnl,
                    "entry_price": row["entry_price"],
                    "ts": session["cursor"],
                }
            )
    unrealized += manual_unrealized
    equity = unallocated + strategy_equity + manual_reserved + manual_unrealized
    return {
        "simulated": True,
        "execution_mode": session["execution_mode"] if session else MODE,
        "account_id": ACCOUNT_ID,
        "initial_capital": initial,
        "unallocated": unallocated,
        "allocated_capital": allocated,
        "active_strategy_equity": strategy_equity,
        "manual_reserved": manual_reserved,
        "manual_equity": manual_reserved + manual_unrealized,
        "equity": equity,
        "realized_pnl": realized,
        "unrealized_pnl": unrealized,
        "fees": fees,
        "slippage_cost": slippage,
        "transaction_costs": fees + slippage,
        "funding": "excluded",
        "positions": positions,
        "active_strategies": active,
        "reconciliation_error": equity - (initial + realized + unrealized - fees),
    }


def checkpoint(execution: Execution) -> dict[str, Any]:
    return {
        "account": asdict(execution.account),
        "pending": execution.pending,
        "entry": execution.entry,
        "decision_equity": execution.decision_equity,
        "order_count": execution.order_count,
    }


def saved_order(db: sqlite3.Connection, key: str, order: dict[str, Any]) -> None:
    db.execute(
        """INSERT INTO paper_orders VALUES (?,?,?)
           ON CONFLICT(instance_id,order_id) DO UPDATE SET body=excluded.body""",
        (key, order["id"], dump(order)),
    )


def release(db: sqlite3.Connection, key: str, cash: float) -> None:
    changed = db.execute(
        "UPDATE paper_instances SET released=1 WHERE id=? AND released=0",
        (key,),
    ).rowcount
    if changed:
        db.execute(
            "UPDATE paper_accounts SET unallocated=unallocated+? WHERE id=?",
            (cash, ACCOUNT_ID),
        )


def next_open(now: int) -> int:
    """The first grid opening strictly after an action is recorded."""
    return (now // STEP + 1) * STEP


def adopt_bar(
    db: sqlite3.Connection,
    row: sqlite3.Row,
    session: sqlite3.Row,
    bar: Candle,
    contract: Contract,
    *,
    observed_at: int | None = None,
    allow_new_signals: bool = True,
    halted: bool = False,
) -> None:
    status, key = row["status"], row["id"]
    state = json.loads(row["checkpoint"])
    if observed_at is not None and bar.ts < state["live_from"]:
        return
    rule, config = saved_rule(db, row["strategy_id"], row["version"], json.loads(row["config"]))
    if state.get("rule"):
        rule.restore(state["rule"])
    execution = Execution(
        config,
        contract,
        Account(**state["account"]),
        [],
        [],
        [],
        [],
        state["pending"],
        state["entry"],
        state["decision_equity"],
        state["order_count"],
    )
    if halted and execution.pending is not None:
        execution.pending["status"] = "canceled"
        saved_order(db, key, execution.pending)
        execution.pending = None
    held = None
    if (
        observed_at is not None
        and execution.pending is not None
        and bar.ts < execution.pending["eligible_open_ts"]
    ):
        held, execution.pending = execution.pending, None
    pending = execution.pending
    previous = json.loads(row["latest"]) if row["latest"] else None
    active_rule = rule if status in ("running", "paused") else None
    mark = execution.observe(
        bar,
        STEP,
        previous["equity"] if previous else None,
        active_rule,
        allow_signals=status == "running" and held is None and allow_new_signals,
    )
    if held is not None:
        execution.pending = held
    end = mark["ts"] == session["end"]
    if pending is not None:
        saved_order(db, key, pending)
    latest_signal = row["latest_signal"]
    for signal, order in zip(execution.signals, execution.orders, strict=True):
        if not end:
            order["status"] = "pending"
        if observed_at is not None:
            order["recorded_at"] = observed_at
            order["eligible_open_ts"] = next_open(observed_at)
            signal["recorded_at"] = observed_at
        saved_order(db, key, order)
        latest_signal = dump(signal)
        db.execute("INSERT INTO paper_signals VALUES (?,?,?)", (key, order["id"], latest_signal))
    for fill in execution.fills:
        if observed_at is not None:
            fill["recorded_at"] = observed_at
        db.execute("INSERT INTO paper_fills VALUES (?,?,?)", (key, fill["order_id"], dump(fill)))
    if end or (status == "stopping" and held is None):
        action = "session_complete" if end else "close_processed"
        status = "stopped"
        execution.pending = None
        log_lifecycle(db, key, mark["ts"], action, status)
    mark["external_cash_flow"] = 0
    saved = {**checkpoint(execution), "rule": rule.checkpoint()}
    if observed_at is not None:
        saved["live_from"] = state["live_from"]
    db.execute("INSERT INTO paper_marks VALUES (?,?,?)", (key, mark["ts"], dump(mark)))
    db.execute(
        """UPDATE paper_instances SET status=?, checkpoint=?, latest=?, latest_signal=?,
           last_evaluated=? WHERE id=?""",
        (
            status,
            dump(saved),
            dump(mark),
            latest_signal,
            mark["ts"] if row["status"] == "running" else row["last_evaluated"],
            key,
        ),
    )
    if status == "stopped" and not execution.account.contracts:
        release(db, key, execution.account.cash)


class PaperDesk:
    def __init__(self, market: MarketStore, path: Path | None = None) -> None:
        self.market = market
        self.store = PaperStore(path or market.path.with_name(f"{market.path.stem}-paper.db"))

    def recover(self) -> None:
        self.store.initialize()
        with self.store.open(write=True) as db:
            db.execute(
                "UPDATE paper_sessions SET status='paused' "
                "WHERE status='playing' AND execution_mode=?",
                (MODE,),
            )
            db.execute(
                "UPDATE paper_live_feed SET state='connecting',boundary=NULL,gap_ts=NULL "
                "WHERE session_id=(SELECT session_id FROM paper_accounts WHERE id=?)",
                (ACCOUNT_ID,),
            )

    def owns_custom(self, strategy_id: str, version: str) -> bool:
        with self.store.open() as db:
            try:
                saved_custom(db, strategy_id, version)
            except DeskError:
                return False
        return True

    def subscriptions(self) -> list[dict[str, Any]]:
        with self.store.open() as db:
            return [instance_view(row) for row in instance_rows(db)]

    def subscribed_ids(self) -> set[str]:
        return {row["strategy_id"] for row in self.subscriptions() if not row["released"]}

    def subscribe(
        self,
        strategy_id: str,
        capital: float,
        values: dict[str, Any],
        request_id: str,
        *,
        version: str | None = None,
        session_id: str | None = None,
        now: int | None = None,
        verify: Callable[[sqlite3.Connection, StrategyRule, ExecutionConfig], None] | None = None,
    ) -> dict[str, Any]:
        with self.store.open(write=True) as db:
            rule, config = saved_rule(
                db, strategy_id, version, {**values, "initial_capital": capital}
            )
            prior = db.execute(
                """SELECT id,strategy_id,version,initial,config FROM paper_subscriptions
                   WHERE request_id=?""",
                (request_id,),
            ).fetchone()
            if prior:
                if (
                    prior["strategy_id"],
                    prior["version"],
                    prior["initial"],
                    json.loads(prior["config"]),
                ) != (
                    strategy_id,
                    rule.spec.strategy_version,
                    capital,
                    config.model_dump(),
                ) or (
                    session_id is not None
                    and instance_row(db, prior["id"])["session_id"] != session_id
                ):
                    raise DeskError(409, "subscription_request_conflict")
                return instance_view(instance_row(db, prior["id"]))
            session = current_session(db) if session_id is not None else None
            if session_id is not None and (
                session is None
                or session["id"] != session_id
                or session["status"] not in ("paused", "playing")
            ):
                raise DeskError(409, "paper_session_required")
            if verify is not None:
                verify(db, rule, config)
            changed = db.execute(
                """UPDATE paper_accounts SET unallocated=unallocated-?
                   WHERE id=? AND unallocated>=?""",
                (capital, ACCOUNT_ID, capital),
            ).rowcount
            if not changed:
                raise DeskError(409, "insufficient_paper_capital")
            subscription, key = uuid4().hex, uuid4().hex
            db.execute(
                "INSERT INTO paper_subscriptions VALUES (?,?,?,?,?,?,?,?)",
                (
                    subscription,
                    request_id,
                    ACCOUNT_ID,
                    strategy_id,
                    rule.spec.strategy_version,
                    dump(config.model_dump()),
                    capital,
                    datetime.now(UTC).isoformat(),
                ),
            )
            state = {
                "account": asdict(Account(capital)),
                "rule": rule.checkpoint(),
                "pending": None,
                "entry": None,
                "order_count": 0,
                "decision_equity": 0,
            }
            if session is not None and session["execution_mode"] == LIVE_MODE:
                recorded_at = now if now is not None else int(datetime.now(UTC).timestamp())
                state["live_from"] = max(session["cursor"], next_open(recorded_at))
            db.execute(
                """INSERT INTO paper_instances(id,subscription_id,status,checkpoint,session_id)
                   VALUES (?,?,?,?,?)""",
                (
                    key,
                    subscription,
                    "running" if session else "subscribed",
                    dump(state),
                    session_id,
                ),
            )
            log_lifecycle(db, key, None, "subscribe", "subscribed")
            if session:
                log_lifecycle(db, key, session["cursor"], "start", "running")
            return instance_view(instance_row(db, subscription))

    def dataset_options(self) -> dict[str, list[dict[str, Any]]]:
        return {
            symbol: [
                {k: d[k] for k in ("id", "request", "finalized_end", "observations", "exchange")}
                for d in self.market.datasets(symbol, "5m")
                if backtestable(d)
            ]
            for symbol in SYMBOLS
        }

    def new_session(self, datasets: dict[str, str], start: int, end: int) -> dict[str, Any] | None:
        if set(datasets) != set(SYMBOLS):
            raise DeskError(422, "aligned_datasets_required")
        contracts = {}
        for symbol, dataset_id in datasets.items():
            report = self.market.dataset(dataset_id)
            if (
                not report
                or not backtestable(report)
                or (symbol, "5m")
                != (
                    report["request"]["symbol"],
                    report["request"]["resolution"],
                )
            ):
                raise DeskError(422, "aligned_datasets_required")
            if (
                start >= end
                or start % STEP
                or end % STEP
                or start < report["request"]["start"]
                or end > report["finalized_end"]
            ):
                raise DeskError(422, "invalid_paper_range")
            contract, _ = verified_dataset(self.market, report)
            contracts[symbol] = asdict(contract)
        return self._open_session(datasets, contracts, start, end, MODE)

    def open_live(
        self, contracts: dict[str, Contract], now: int, *, history_bars: int = 0
    ) -> dict[str, Any]:
        start = (now // STEP - history_bars) * STEP if history_bars else next_open(now)
        result = self._open_session(
            {}, {k: asdict(v) for k, v in contracts.items()}, start, LIVE_END, LIVE_MODE
        )
        assert result is not None
        return result

    def _open_session(
        self, datasets: dict[str, str], contracts: dict[str, Any], start: int, end: int, mode: str
    ) -> dict[str, Any] | None:
        with self.store.open(write=True) as db:
            prior = current_session(db)
            if prior:
                if mode == LIVE_MODE and prior["execution_mode"] == LIVE_MODE:
                    return session_view(prior)
                busy = db.execute(
                    """SELECT 1 FROM paper_instances WHERE session_id=? AND released=0 LIMIT 1""",
                    (prior["id"],),
                ).fetchone()
                manual = db.execute("SELECT 1 FROM paper_manual_positions LIMIT 1").fetchone()
                if (
                    busy
                    or manual
                    or (prior["status"] == "playing" and prior["execution_mode"] == MODE)
                ):
                    raise DeskError(409, "paper_session_has_exposure")
                db.execute("UPDATE paper_sessions SET status='archived' WHERE id=?", (prior["id"],))
            key = uuid4().hex
            status = "playing" if mode == LIVE_MODE else "paused"
            if mode == LIVE_MODE:
                datasets = {
                    symbol: f"delta_india_public_live:{key}:{symbol}:5m" for symbol in contracts
                }
            db.execute(
                """INSERT INTO paper_sessions
                   (id,start,end,cursor,status,speed,datasets,contracts,execution_mode)
                   VALUES (?,?,?,?,?,1,?,?,?)""",
                (key, start, end, start, status, dump(datasets), dump(contracts), mode),
            )
            if mode == LIVE_MODE:
                db.execute("INSERT INTO paper_live_feed VALUES (?,'connecting',NULL,NULL)", (key,))
            db.execute("UPDATE paper_accounts SET session_id=? WHERE id=?", (key, ACCOUNT_ID))
            return session_view(current_session(db))

    def control_strategy(
        self,
        subscription_id: str,
        action: str,
        policy: str | None,
        *,
        now: int | None = None,
    ) -> dict[str, Any]:
        with self.store.open(write=True) as db:
            row = instance_row(db, subscription_id)
            session = current_session(db)
            status, key, bound = row["status"], row["id"], row["session_id"]
            cursor = session["cursor"] if session else None
            state = json.loads(row["checkpoint"])
            if action == "start" and status == "subscribed":
                if session is None or session["status"] in ("completed", "archived"):
                    raise DeskError(409, "paper_session_required")
                status, bound = "running", session["id"]
                if session["execution_mode"] == LIVE_MODE:
                    recorded_at = now if now is not None else int(datetime.now(UTC).timestamp())
                    state["live_from"] = max(session["cursor"], next_open(recorded_at))
            elif action == "pause" and status == "running":
                status = "paused"
            elif action == "resume" and status == "paused" and session and cursor < session["end"]:
                status = "running"
            elif (
                action == "stop"
                and status in ("subscribed", "running", "paused", "stopped")
                and (not row["released"])
            ):
                if policy not in ("retain", "close"):
                    raise DeskError(422, "paper_stop_policy_required")
                status = "stopped"
                if not state["account"]["contracts"]:
                    release(db, key, state["account"]["cash"])
                elif policy == "close":
                    if session is None or cursor is None or cursor >= session["end"]:
                        raise DeskError(409, "paper_no_next_candle")
                    status = "stopping"
            else:
                raise DeskError(409, "invalid_paper_transition")
            if action in ("pause", "stop") and state["pending"]:
                state["pending"]["status"] = "canceled"
                saved_order(db, key, state["pending"])
                state["pending"] = None
            if status == "stopping" and cursor is not None:
                state["order_count"] += 1
                state["pending"] = {
                    "id": state["order_count"],
                    "ts": cursor,
                    "decision_bar_ts": cursor - STEP,
                    "side": "sell",
                    "status": "pending",
                    "reason": "stop_close",
                }
                if session and session["execution_mode"] == LIVE_MODE:
                    recorded_at = now if now is not None else int(datetime.now(UTC).timestamp())
                    state["pending"]["recorded_at"] = recorded_at
                    state["pending"]["eligible_open_ts"] = max(cursor, next_open(recorded_at))
                saved_order(db, key, state["pending"])
            db.execute(
                "UPDATE paper_instances SET status=?,session_id=?,checkpoint=? WHERE id=?",
                (status, bound, dump(state), key),
            )
            log_lifecycle(db, key, cursor, action, status, policy)
            return instance_view(instance_row(db, subscription_id))

    def session(self) -> dict[str, Any] | None:
        with self.store.open() as db:
            return session_view(current_session(db))

    def control_session(
        self,
        action: str,
        session_id: str,
        cursor: int | None,
        count: int,
        speed: int | None,
        *,
        worker: bool = False,
    ) -> dict[str, Any] | None:
        with self.store.open(write=True) as db:
            row = current_session(db)
            if row is None or row["id"] != session_id:
                raise DeskError(409, "stale_paper_session")
            if row["execution_mode"] == LIVE_MODE:
                raise DeskError(409, "live_market_controls_unavailable")
            if action == "step":
                if row["cursor"] != cursor or row["status"] != ("playing" if worker else "paused"):
                    raise DeskError(409, "stale_paper_cursor")
                self.advance(db, row, count)
            elif action == "speed" and speed is not None:
                db.execute("UPDATE paper_sessions SET speed=? WHERE id=?", (speed, session_id))
            elif action in ("play", "pause") and row["status"] in ("paused", "playing"):
                status = "playing" if action == "play" else "paused"
                db.execute(
                    "UPDATE paper_sessions SET status=?,last_error=NULL WHERE id=?",
                    (status, session_id),
                )
            else:
                raise DeskError(409, "invalid_paper_transition")
            return session_view(current_session(db))

    def pause_on_error(self, session_id: str, cursor: int, code: str) -> None:
        with self.store.open(write=True) as db:
            db.execute(
                """UPDATE paper_sessions SET status='paused',last_error=?
                   WHERE id=? AND cursor=? AND status='playing'""",
                (code, session_id, cursor),
            )

    def advance(self, db: sqlite3.Connection, row: sqlite3.Row, count: int) -> None:
        start, end = row["cursor"], min(row["end"], row["cursor"] + count * STEP)
        tapes = [self.market.bars(HistoryWindow(symbol, "5m", start, end)) for symbol in SYMBOLS]
        if any([bar.ts for bar in tape] != list(range(start, end, STEP)) for tape in tapes):
            raise DeskError(409, "paper_market_gap")
        contracts = {k: Contract(**v) for k, v in json.loads(row["contracts"]).items()}
        for pair in zip(*tapes, strict=True):
            bars = dict(zip(SYMBOLS, pair, strict=True))
            self._apply_pair(
                db,
                row,
                ClosedMarketEvent(row["id"], "historical_replay", bars[SYMBOLS[0]].ts, bars),
                contracts,
            )

    def _apply_pair(
        self,
        db: sqlite3.Connection,
        row: sqlite3.Row,
        event: ClosedMarketEvent,
        contracts: dict[str, Contract],
        *,
        observed_at: int | None = None,
        allow_new_signals: bool = True,
        halted: bool = False,
    ) -> None:
        if event.session_id != row["id"] or event.candles.keys() != contracts.keys():
            raise DeskError(409, "paper_market_session_mismatch")
        bars = event.candles
        sql = (
            INSTANCE_QUERY
            + """
            WHERE i.session_id=? AND i.released=0
                AND i.status IN ('running','paused','stopping','stopped') ORDER BY i.id
        """
        )
        for strategy in list(db.execute(sql, (row["id"],))):
            symbol = json.loads(strategy["definition"])["instrument"]
            adopt_bar(
                db,
                strategy,
                row,
                bars[symbol],
                contracts[symbol],
                observed_at=observed_at,
                allow_new_signals=allow_new_signals,
                halted=halted,
            )
        ts = event.closed_at
        db.execute(
            "UPDATE paper_sessions SET cursor=?,status=?,market=? WHERE id=?",
            (
                ts,
                "completed" if ts == row["end"] else row["status"],
                dump({symbol: asdict(bar) for symbol, bar in bars.items()}),
                row["id"],
            ),
        )
        snapshot = account_view(db)
        del snapshot["positions"]
        db.execute(
            "INSERT INTO paper_account_marks VALUES (?,?,?)",
            (row["id"], ts, dump({"ts": ts, **snapshot})),
        )

    def commit_live(
        self,
        session_id: str,
        cursor: int,
        cutoff: int,
        pairs: list[dict[str, Candle]],
        observed_at: int,
        gap: int | None,
        *,
        halted: bool = False,
    ) -> None:
        # The receipt, strategy checkpoints, ledger and cursor use one SQLite write lock.
        with self.store.open(write=True) as db:
            row = current_session(db)
            if row is None or (row["id"], row["cursor"], row["execution_mode"]) != (
                session_id,
                cursor,
                LIVE_MODE,
            ):
                return
            contracts = {k: Contract(**v) for k, v in json.loads(row["contracts"]).items()}
            for bars in pairs:
                close = cursor + STEP
                if (
                    close > min(cutoff, observed_at)
                    or bars.keys() != contracts.keys()
                    or any(bar.ts != cursor for bar in bars.values())
                ):
                    raise DeskError(409, "paper_market_gap")
                db.executemany(
                    "INSERT INTO paper_live_candles VALUES (?,?,?,?,?)",
                    (
                        (session_id, symbol, cursor, observed_at, dump(asdict(bar)))
                        for symbol, bar in bars.items()
                    ),
                )
                self._apply_pair(
                    db,
                    row,
                    ClosedMarketEvent(session_id, "delta_india_live", cursor, bars),
                    contracts,
                    observed_at=observed_at,
                    halted=halted,
                    allow_new_signals=not halted
                    and close == cutoff
                    and observed_at - close <= LIVE_SIGNAL_MAX_AGE,
                )
                cursor = close
            state = "gap" if gap is not None else "recovering" if cursor < cutoff else "connected"
            db.execute(
                "UPDATE paper_live_feed SET state=?,boundary=?,gap_ts=? WHERE session_id=?",
                (state, cutoff, gap, session_id),
            )

    def detail(self, subscription_id: str, stride: int = 1) -> dict[str, Any]:
        with self.store.open() as db:
            row = instance_row(db, subscription_id)
            item = instance_view(row)
            session = db.execute(
                "SELECT * FROM paper_sessions WHERE id=?", (row["session_id"],)
            ).fetchone()
            provenance = json.loads(session["datasets"])[item["instrument"]] if session else None
            attrs = {
                "simulated": True,
                "execution_mode": item["execution_mode"],
                "strategy_instance_id": row["id"],
                "strategy_definition_id": row["strategy_id"],
                "strategy_version": row["version"],
                "source_type": item["source_type"],
                "subscription_id": subscription_id,
                "execution_session_id": row["session_id"],
                "backtest_run_id": None,
                "instrument_ids": [item["instrument"]],
                "sampling_interval": "5m",
                "allocated_capital": row["initial"],
                "market_data_provenance": provenance,
            }
            records = {}
            for kind, col in (
                ("orders", "order_id"),
                ("signals", "order_id"),
                ("fills", "order_id"),
                ("marks", "ts"),
            ):
                records[kind] = [
                    {**attrs, **json.loads(body)}
                    for (body,) in db.execute(
                        f"SELECT body FROM paper_{kind} WHERE instance_id=? ORDER BY {col}",
                        (row["id"],),
                    )
                ]
            marks = records.pop("marks")
            selected = marks[::stride]
            if marks and selected[-1]["ts"] != marks[-1]["ts"]:
                selected.append(marks[-1])
            lifecycle = [
                dict(event)
                for event in db.execute(
                    """SELECT ts,action,status,policy FROM paper_lifecycle
                       WHERE instance_id=? ORDER BY seq""",
                    (row["id"],),
                )
            ]
            return {
                "simulated": True,
                "instance": item,
                "session": session_view(session),
                "equity": selected,
                "stride": stride,
                "lifecycle": lifecycle,
                **records,
                "costs": {
                    k: v
                    for k, v in json.loads(row["checkpoint"])["account"].items()
                    if k in ("fees", "slippage")
                },
                "funding": "excluded",
                "return_observation_count": sum(r["periodic_return"] is not None for r in marks),
            }

    def account(self) -> dict[str, Any]:
        with self.store.open() as db:
            return account_view(db)

    def account_history(self, session_id: str) -> list[dict[str, Any]]:
        with self.store.open() as db:
            return [
                json.loads(body)
                for (body,) in db.execute(
                    "SELECT body FROM paper_account_marks WHERE session_id=? ORDER BY ts",
                    (session_id,),
                )
            ]
