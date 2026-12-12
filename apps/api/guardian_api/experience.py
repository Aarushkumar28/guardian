"""Accelerated, synchronized public Delta candles for the interactive paper workspace."""

from __future__ import annotations

import gzip
import json
import sqlite3
from dataclasses import asdict, replace
from datetime import datetime
from itertools import combinations
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from guardian_api.backtest import ExecutionConfig, StrategyRule, execute
from guardian_api.custom_store import saved_rule
from guardian_api.desk import DeskError
from guardian_api.historical_paper import (
    LIVE_END,
    SYMBOLS,
    PaperDesk,
    account_view,
    current_session,
    instance_rows,
    instance_view,
)
from guardian_api.market_data import Candle, Contract, HistoryWindow, MarketStore, ingest
from guardian_api.marketplace import equity_samples
from guardian_api.paper_demo import proposal, queue_cuts
from guardian_api.paper_storage import MODE, STEP, dump
from guardian_api.strategy_registry import resolve
from guardian_api.unified_paper import assess, marketplace_fit, read_book
from guardian_risk.return_comparison import ReturnBar, aggregate, align, coefficient

DAY = 86400
HOUR = 3600
FEATURED = ("btc-momentum", "alpha-trend-eth", "btc-mean-reversion", "btc-breakout")


class Recording:
    """Seven days of prior evidence, followed by a contiguous four-asset replay."""

    page_size = 1999

    def __init__(self) -> None:
        path = Path(__file__).with_name("recordings") / "delta-5m.json.gz"
        payload = json.loads(gzip.decompress(path.read_bytes()))
        self.start, self.end = int(payload["start"]), int(payload["end"])
        self.opening = self.start + 7 * DAY
        self.source_endpoint = str(payload["source"])
        self.retrieved = datetime.fromisoformat(payload["retrieved_at"])
        self.bars = {
            symbol: [Candle(*values) for values in asset["bars"]]
            for symbol, asset in payload["assets"].items()
        }
        self.contracts = {k: Contract(**v["contract"]) for k, v in payload["assets"].items()}
        if any(
            [bar.ts for bar in bars] != list(range(self.start, self.end, STEP))
            for bars in self.bars.values()
        ):
            raise ValueError("recording is not aligned")

    def product(self, symbol: str) -> object:
        item = self.contracts[symbol]
        return {
            "id": item.product_id,
            "symbol": symbol,
            "contract_type": "perpetual_futures",
            "notional_type": "vanilla",
            "quoting_asset": {"symbol": "USD"},
            "settling_asset": {"symbol": item.settlement},
            "contract_unit_currency": item.underlying,
            "contract_value": item.multiplier,
            "tick_size": item.tick,
        }

    def page(self, symbol: str, resolution: str, start: int, stop: int) -> list[object]:
        return [
            {"time": bar.ts, **asdict(bar)}
            for bar in self.bars[symbol][(start - self.start) // STEP : (stop - self.start) // STEP]
        ]

    def at(self, ts: int) -> dict[str, Candle]:
        index = (ts - self.start) // STEP
        size = len(self.bars["BTCUSD"])
        lap, offset = divmod(index, size)
        # A reflected path joins at the last traded price and preserves cross-asset timing.
        # After the observed interval the entire path is explicitly labeled simulated.
        if lap == 0:
            return {k: bars[offset] for k, bars in self.bars.items()}
        if lap % 2:
            return {
                k: replace(
                    bars[-1 - offset],
                    ts=ts,
                    open=bars[-1 - offset].close,
                    close=bars[-1 - offset].open,
                )
                for k, bars in self.bars.items()
            }
        return {k: replace(bars[offset], ts=ts) for k, bars in self.bars.items()}


class ExperienceDesk(PaperDesk):
    def __init__(self, market: MarketStore, path: Path, tape: Recording) -> None:
        super().__init__(market, path)
        self.tape = tape

    def recover(self) -> None:
        self.store.initialize()
        tape = self.tape
        datasets = {}
        for symbol in SYMBOLS:
            window = HistoryWindow(symbol, "5m", tape.start, tape.opening)
            existing = next(
                (
                    d
                    for d in self.market.datasets(symbol, "5m")
                    if d["request"] == asdict(window)
                    and d["source_endpoint"] == tape.source_endpoint
                ),
                None,
            )
            datasets[symbol] = (
                existing["id"]
                if existing
                else ingest(tape, self.market, window, now=tape.retrieved).id
            )
        with self.store.open(write=True) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS experience_decisions (id TEXT PRIMARY KEY, body TEXT)"
            )
        if self.session() is None:
            session = self._open_session(
                datasets,
                {k: asdict(c) for k, c in tape.contracts.items()},
                tape.opening - STEP,
                LIVE_END,
                MODE,
            )
            assert session is not None
        # An interrupted initial setup has no market yet. Respect an existing deliberate pause.
        with self.store.open(write=True) as db:
            row = current_session(db)
            assert row is not None
            if row["start"] != tape.opening - STEP or row["end"] != LIVE_END:
                raise RuntimeError("market experience needs its own paper ledger")
            if row["market"] is None:
                self.advance(db, row, 1)
                db.execute("UPDATE paper_sessions SET status='playing' WHERE id=?", (row["id"],))

    def advance(
        self, db: sqlite3.Connection, row: sqlite3.Row, count: int, *, halted: bool = False
    ) -> None:
        for ts in range(row["cursor"], row["cursor"] + count * STEP, STEP):
            self._apply_pair(
                db,
                row,
                self.tape.at(ts),
                self.tape.contracts,
                halted=halted,
                allow_new_signals=not halted,
            )

    def tick(self, halted: bool) -> None:
        with self.store.open(write=True) as db:
            row = current_session(db)
            if row and row["status"] == "playing":
                self.advance(db, row, row["speed"], halted=halted)

    def frame(self) -> dict[str, Any]:
        with self.store.open() as db:
            row = current_session(db)
            assert row is not None
            cursor = row["cursor"]
            account = account_view(db)
            instances = [instance_view(r) for r in instance_rows(db) if not r["released"]]
            activity = [
                dict(r)
                for r in db.execute(
                    """
                SELECT * FROM (
                    SELECT json_extract(d.body,'$.name') name,
                    json_extract(d.body,'$.instrument') symbol,
                    json_extract(f.body,'$.side') side,json_extract(f.body,'$.price') price,
                    json_extract(f.body,'$.ts') ts, f.instance_id || ':' || f.order_id id
                    FROM paper_fills f JOIN paper_instances i ON i.id=f.instance_id
                    JOIN paper_subscriptions s ON s.id=i.subscription_id
                    JOIN paper_definitions d ON d.id=s.strategy_id AND d.version=s.version
                    WHERE i.session_id=?
                    UNION ALL SELECT 'Manual paper trade', json_extract(body,'$.symbol'),
                    json_extract(body,'$.side'),json_extract(body,'$.fill_price'),json_extract(body,'$.ts'),
                    request_id FROM paper_manual_fills WHERE session_id=?
                ) ORDER BY ts DESC,id DESC LIMIT 6""",
                    (row["id"], row["id"]),
                )
            ]
        assets: dict[str, Any] = {k: {"candles": [], "spark": []} for k in self.tape.bars}
        for ts in range((cursor - DAY) // HOUR * HOUR, cursor, STEP):
            for symbol, bar in self.tape.at(ts).items():
                asset = assets[symbol]
                bars = asset["candles"]
                hour = ts // HOUR * HOUR
                if not bars or bars[-1]["time"] != hour:
                    bars.append(
                        {
                            "time": hour,
                            "open": bar.open,
                            "high": bar.high,
                            "low": bar.low,
                            "close": bar.close,
                        }
                    )
                else:
                    last = bars[-1]
                    last.update(
                        high=max(bar.high, last["high"]),
                        low=min(bar.low, last["low"]),
                        close=bar.close,
                    )
                if ts >= cursor - HOUR * 3:
                    asset["spark"].append(bar.close)
                asset["price"] = bar.close
        for symbol, prior in self.tape.at(cursor - DAY - STEP).items():
            assets[symbol]["change"] = assets[symbol]["price"] / prior.close - 1
        return {
            "simulated": True,
            "session_id": row["id"],
            "as_of": cursor,
            "speed": row["speed"],
            "state": row["status"],
            "observed": cursor <= self.tape.end,
            "assets": assets,
            "activity": activity,
            "account": account,
            "instances": instances,
        }

    def sample(self, strategy: str, version: str | None, values: dict[str, Any]) -> dict[str, Any]:
        with self.store.open() as db:
            rule, config = saved_rule(db, strategy, version, values)
        symbol = rule.spec.instrument
        return execute(
            self.tape.bars[symbol][: (self.tape.opening - self.tape.start) // STEP],
            self.tape.contracts[symbol],
            config,
            "delta-recorded-prefix",
            strategy=rule,
        )


class Control(BaseModel):
    action: Literal["pause", "play", "speed"]
    speed: Literal[1, 5, 10] | None = None


class Entry(BaseModel):
    strategy_id: str
    version: str | None = None
    capital: float = Field(ge=1, le=50000, allow_inf_nan=False)
    config: dict[str, Any] = Field(default_factory=dict)
    request_id: str = Field(min_length=8, max_length=80)
    snapshot_id: str


class Reduction(BaseModel):
    snapshot_id: str


def experience_router(paper: ExperienceDesk) -> APIRouter:
    router = APIRouter(prefix="/experience")
    router.get("/market")(paper.frame)

    @router.post("/control")
    def control(body: Control) -> dict[str, Any] | None:
        session = paper.session()
        assert session is not None
        return paper.control_session(body.action, session["id"], None, 1, body.speed)

    @router.get("/catalog")
    def catalog() -> dict[str, Any]:
        items = []
        for key in FEATURED:
            rule, config, category = resolve(key)
            run = paper.sample(key, None, {})
            items.append(
                {
                    "id": key,
                    "name": rule.spec.name,
                    "symbol": rule.spec.instrument,
                    "category": category,
                    "description": rule.spec.entry,
                    "defaults": config.model_dump(),
                    "spark": equity_samples(run["equity"]),
                    "return": run["metrics"]["total_return"],
                }
            )
        return {
            "simulated": True,
            "items": items,
            "start": paper.tape.start,
            "end": paper.tape.opening,
        }

    @router.get("/relationships")
    def relationships() -> dict[str, Any]:
        with paper.store.open() as db:
            rows = [r for r in instance_rows(db) if not r["released"]]
        returns = {}
        for r in rows:
            run = paper.sample(r["strategy_id"], r["version"], json.loads(r["config"]))
            returns[r["id"]] = aggregate(
                [ReturnBar(m["ts"], m["periodic_return"], m["equity"]) for m in run["equity"]], HOUR
            )
        pairs = []
        for left, right in combinations(returns, 2):
            aligned = align(returns[left], returns[right])
            rho = coefficient([x for _, x, _ in aligned], [y for _, _, y in aligned], "pearson")
            pairs.append({"left": left, "right": right, **asdict(rho)})
        return {
            "simulated": True,
            "pairs": pairs,
            "start": paper.tape.start,
            "end": paper.tape.opening,
        }

    @router.post("/activate")
    def activate(body: Entry, request: Request) -> dict[str, Any]:
        desk = request.app.state.desk
        with desk.lock:
            if desk.settings["kill_switch"]:
                raise DeskError(409, "kill_switch")
            session = paper.session()
            if session is None:
                raise DeskError(409, "paper_session_required")

            def verify(db: sqlite3.Connection, rule: StrategyRule, config: ExecutionConfig) -> None:
                book = read_book(db, 0)
                if book.revision != body.snapshot_id or book.unavailable:
                    raise DeskError(409, "snapshot_changed")
                fit = marketplace_fit(
                    book, rule.spec.instrument, config, assess(book, book.positions)
                )
                if fit["status"] != "estimated":
                    raise DeskError(409, fit["status"])

            return paper.subscribe(
                body.strategy_id,
                body.capital,
                body.config,
                body.request_id,
                version=body.version,
                session_id=session["id"],
                verify=verify,
            )

    @router.post("/reduction/preview")
    def preview(request: Request) -> dict[str, Any]:
        with request.app.state.desk.lock, paper.store.open(write=True) as db:
            row = current_session(db)
            assert row is not None
            db.execute("UPDATE paper_sessions SET status='paused' WHERE id=?", (row["id"],))
            suggestion = proposal(read_book(db, 0), trigger=True)
            if suggestion and suggestion["after"] < suggestion["before"]:
                suggestion["reason"] = (
                    "Trim open strategy positions by half, rounded down to contract lots."
                )
            else:
                suggestion = None
            return {"simulated": True, "suggestion": suggestion}

    @router.post("/reduction/approve")
    def approve(body: Reduction, request: Request) -> dict[str, Any]:
        desk = request.app.state.desk
        with desk.lock, paper.store.open(write=True) as db:
            prior = db.execute(
                "SELECT body FROM experience_decisions WHERE id=?", (body.snapshot_id,)
            ).fetchone()
            if prior:
                return dict(json.loads(prior[0]))
            if desk.settings["kill_switch"]:
                raise DeskError(409, "kill_switch")
            book = read_book(db, 0)
            if (
                book.revision != body.snapshot_id
                or not book.session
                or book.session["status"] != "paused"
            ):
                raise DeskError(409, "snapshot_changed")
            suggestion = proposal(book, trigger=True)
            if not suggestion or suggestion["after"] >= suggestion["before"]:
                raise DeskError(409, "no_paper_suggestion")
            orders = queue_cuts(db, suggestion["cuts"], book.session["cursor"])
            paper.advance(db, book.session, 1)
            fills = [
                db.execute(
                    "SELECT body FROM paper_fills WHERE instance_id=? AND order_id=?", o
                ).fetchone()
                for o in orders
            ]
            if not all(fills):
                raise DeskError(409, "paper_reduction_not_filled")
            result = {
                "simulated": True,
                "fills": [json.loads(f[0]) for f in fills],
                "snapshot_id": body.snapshot_id,
            }
            db.execute(
                "INSERT INTO experience_decisions VALUES (?,?)", (body.snapshot_id, dump(result))
            )
            return result

    return router
