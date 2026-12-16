"""Accelerated, synchronized public Delta candles for the interactive paper workspace."""

from __future__ import annotations

import gzip
import json
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import UTC, datetime
from functools import lru_cache
from itertools import combinations, pairwise
from os import environ
from pathlib import Path
from random import Random
from statistics import mean, stdev
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from guardian_api.backtest import (
    Account,
    Execution,
    ExecutionConfig,
    StrategyRule,
    execute,
    fill_price,
)
from guardian_api.custom_rules import CustomConfig, CustomRule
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
from guardian_api.intelligence import mark, normalized_equity, thin
from guardian_api.market_data import (
    Candle,
    Contract,
    HistoryWindow,
    MarketStore,
    contract_from_payload,
    ingest,
    integrity,
)
from guardian_api.market_event import ClosedMarketEvent
from guardian_api.marketplace import equity_samples
from guardian_api.paper_demo import proposal, queue_cuts
from guardian_api.paper_storage import ACCOUNT_ID, MODE, STEP, dump
from guardian_api.settings import Settings
from guardian_api.strategy_registry import resolve
from guardian_api.unified_paper import PaperBook, assess, marketplace_fit, read_book, risk_view
from guardian_risk.linear_stress import fixed_shock, hourly_book_volatility
from guardian_risk.return_comparison import Method, aggregate, align, coefficient, rolling

DAY = 86400
HOUR = 3600
FEATURED = ("btc-momentum", "alpha-trend-eth", "btc-mean-reversion", "btc-breakout")


class Recording:
    """Seven days of prior evidence, followed by a contiguous four-asset replay."""

    page_size = 1999
    event_label: str | None = None

    @classmethod
    def configured(cls, settings: Settings) -> Recording:
        directory = settings.recordings_dir
        if settings.public_deployment and not settings.delta_distribution_authorized:
            directory = None
        recording = cls(directory, synthetic=directory is None)
        recording.reusable = settings.reusable_scenarios
        return recording

    def __init__(self, directory: Path | None = None, *, synthetic: bool = False) -> None:
        local = directory or (
            Path(value) if (value := environ.get("GUARDIAN_RECORDINGS_DIR")) else None
        )
        self.reusable: Path | None = None
        self.synthetic = synthetic or local is None
        self.archive = local / "delta-event-days.json" if local and not self.synthetic else None
        if self.synthetic or local is None:
            self._generate()
            return
        path = local / "delta-5m.json.gz"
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

    def _generate(self) -> None:
        """Offline fixture with common and idiosyncratic shocks and a changing drift."""
        self.start = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())
        self.opening = self.start + 7 * DAY
        self.end = self.start + 14 * DAY
        self.retrieved = datetime.fromtimestamp(self.end, UTC)
        self.source_endpoint = "guardian:synthetic"
        assets = ("BTCUSD", "ETHUSD", "SOLUSD", "XRPUSD")
        values = dict(zip(assets, (60_000.0, 2_500.0, 120.0, 0.6), strict=True))
        self.contracts = {
            symbol: Contract(symbol, index, symbol[:-3], "USD", 0.001, 0.0001)
            for index, symbol in enumerate(assets, 1)
        }
        self.bars = {symbol: [] for symbol in assets}
        rng = Random(42)
        for ts in range(self.start, self.end, STEP):
            day = (ts - self.start) // DAY
            drift = -0.001 if day in (3, 9) else 0.0006 if day in (4, 10) else 0.0
            noise = rng.gauss(drift, 0.003 if day in (3, 9, 11) else 0.0009)
            for symbol, opening in values.items():
                close = opening * (1 + noise + rng.gauss(0, 0.0005))
                self.bars[symbol].append(
                    Candle(ts, opening, max(opening, close), min(opening, close), close, None)
                )
                values[symbol] = close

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


def paper_activity(db: sqlite3.Connection, key: str) -> list[dict[str, Any]]:
    return [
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
            (key, key),
        )
    ]


def live_workspace_frame(
    live: PaperDesk, snapshot: dict[str, Any], quotes: dict[str, Any]
) -> dict[str, Any]:
    """Adapt the live feed to the same market and portfolio views as replay."""
    with live.store.open() as db:
        row = current_session(db)
        account = account_view(db)
        strategies = [instance_view(r) for r in instance_rows(db)]
        activity = paper_activity(db, row["id"]) if row else []
    assets = {}
    last_update = snapshot["as_of"] or 0
    for symbol, bars in snapshot["bars"].items():
        hourly: list[dict[str, Any]] = []
        for bar in bars:
            hour = bar["time"] // HOUR * HOUR
            if not hourly or hourly[-1]["time"] != hour:
                hourly.append({**bar, "time": hour})
            else:
                prev = hourly[-1]
                prev.update(
                    high=max(prev["high"], bar["high"]),
                    low=min(prev["low"], bar["low"]),
                    close=bar["close"],
                )
        tick = quotes.get(symbol, {}).get("last_trade")
        price = tick["value"] if tick else snapshot["prices"].get(symbol)
        if tick:
            last_update = max(last_update, tick["timestamp_us"] // 1_000_000)
        history = [bar["close"] for bar in bars[-36:]]
        if price is not None:
            history.append(price)
        assets[symbol] = dict(
            price=price, candles=hourly, raw_candles=bars, spark=history, change=None
        )
    return dict(
        simulated=True,
        state=snapshot["state"],
        as_of=last_update,
        source=snapshot["source"],
        observed=True,
        speed=1,
        assets=assets,
        account=account,
        instances=strategies,
        stopped=[],
        activity=activity,
    )


class ExperienceDesk(PaperDesk):
    bounded_replay = False

    def __init__(self, market: MarketStore, path: Path, tape: Recording) -> None:
        super().__init__(market, path)
        self.tape = tape
        self._sample_recording = lru_cache(maxsize=24)(self._run_sample)

    def recover(self) -> None:
        self.store.initialize()
        tape = self.tape
        datasets = {}
        for symbol in SYMBOLS:
            if tape.synthetic:
                datasets[symbol] = tape.source_endpoint + ":" + symbol
                continue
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
            db.execute(
                "CREATE TABLE IF NOT EXISTS scenario_experiments (id TEXT PRIMARY KEY, body TEXT)"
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
        source: Literal["synthetic", "historical_replay"] = (
            "synthetic" if self.tape.synthetic else "historical_replay"
        )
        for ts in range(row["cursor"], row["cursor"] + count * STEP, STEP):
            self._apply_pair(
                db,
                row,
                ClosedMarketEvent(row["id"], source, ts, self.tape.at(ts)),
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
            session_rows = instance_rows(db)
            instances = [instance_view(r) for r in session_rows if not r["released"]]
            stopped = [
                instance_view(r)
                for r in session_rows
                if r["released"] and r["session_id"] == row["id"]
            ]
            activity = paper_activity(db, row["id"])
        assets: dict[str, Any] = {
            k: {"candles": [], "raw_candles": [], "spark": []} for k in self.tape.bars
        }
        for ts in range((cursor - DAY) // HOUR * HOUR, cursor, STEP):
            for symbol, bar in self.tape.at(ts).items():
                asset = assets[symbol]
                asset["raw_candles"].append(
                    {
                        "time": ts,
                        "open": bar.open,
                        "high": bar.high,
                        "low": bar.low,
                        "close": bar.close,
                    }
                )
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
            "observed": not self.tape.synthetic and cursor <= self.tape.end,
            "source": self.tape.source_endpoint,
            "assets": assets,
            "activity": activity,
            "account": account,
            "instances": instances,
            "stopped": stopped,
        }

    def sample(self, strategy: str, version: str | None, values: dict[str, Any]) -> dict[str, Any]:
        return self._sample_recording(strategy, version, json.dumps(values, sort_keys=True))

    def _run_sample(self, strategy: str, version: str | None, values: str) -> dict[str, Any]:
        with self.store.open() as db:
            rule, config = saved_rule(db, strategy, version, json.loads(values))
        symbol = rule.spec.instrument
        return execute(
            self.tape.bars[symbol][: (self.tape.opening - self.tape.start) // STEP],
            self.tape.contracts[symbol],
            config,
            self.tape.source_endpoint,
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


ReductionKind = Literal["trim", "close"]


class CandidateFit(BaseModel):
    strategy_id: str
    version: str | None = None
    capital: float = Field(ge=1, le=50000, allow_inf_nan=False)
    config: dict[str, Any] = Field(default_factory=dict)


class Reduction(BaseModel):
    snapshot_id: str
    kind: ReductionKind = "trim"
    percent: int | None = Field(default=None, ge=1, le=100)
    target: str | None = None


def scenario_windows(tape: Recording) -> tuple[str, list[dict[str, Any]]]:
    day_bars = DAY // STEP
    btc = tape.bars["BTCUSD"]
    days = [btc[i : i + day_bars] for i in range(0, len(btc) - day_bars + 1, day_bars)]

    def change(day: list[Candle]) -> float:
        return day[-1].close / day[0].open - 1

    def span(day: list[Candle]) -> float:
        return (max(bar.high for bar in day) - min(bar.low for bar in day)) / day[0].open

    bullish = max(days, key=change)
    sideways = min((day for day in days if day is not bullish), key=span)
    swing = max(
        (day for day in days if day is not bullish and day is not sideways),
        key=lambda day: span(day) - abs(change(day)),
    )

    def window(
        label: str, day: list[Candle], category: str, reference: str | None = None
    ) -> dict[str, Any]:
        peak = day[0].open
        drawdown = 0.0
        for bar in day:
            peak = max(peak, bar.close)
            drawdown = max(drawdown, 1 - bar.close / peak)
        returns = [right.close / left.close - 1 for left, right in pairwise(day)]
        return {
            "label": label,
            "category": category,
            "playable": True,
            "observed": not tape.synthetic,
            "source": tape.source_endpoint,
            "observations": len(day),
            "interval_seconds": STEP,
            "instrument": "BTCUSD",
            "contract_type": "linear perpetual",
            "missing": [],
            "checksum": integrity([bar.values() for bar in day]),
            "max_drawdown": drawdown,
            "volatility_per_bar": stdev(returns),
            "bars": day,
            "start": day[0].ts,
            "end": day[-1].ts + STEP,
            "change": change(day),
            "reference": reference,
            "prices": [{"ts": bar.ts + STEP, "value": bar.close} for bar in day],
        }

    path = tape.archive
    archive = json.loads(path.read_text()) if path and path.is_file() else {"items": []}
    events = []
    for item in archive["items"]:
        day = [Candle(*row) for row in item["bars"]]
        if [bar.ts for bar in day] != list(range(item["start"], item["end"], STEP)):
            raise ValueError("historical event candles are not aligned")
        events.append(window(item["label"], day, "Historical event", item["reference"]))
    if tape.reusable is not None:
        reusable = json.loads(tape.reusable.read_text())
        if not reusable["license"].startswith("https://") or not reusable["source"].startswith(
            "https://"
        ):
            raise ValueError("reusable scenarios require source and license URLs")
        for item in reusable["items"]:
            if item["instrument"] != "BTCUSD" or item["contract_type"] != "linear perpetual":
                raise ValueError("reusable scenarios require traded BTCUSD linear perpetual data")
            day = [Candle(*row) for row in item["bars"]]
            length = item["end"] - item["start"]
            if (
                not DAY <= length <= 90 * DAY
                or item["start"] % STEP
                or item["end"] % STEP
                or [bar.ts for bar in day] != list(range(item["start"], item["end"], STEP))
            ):
                raise ValueError("reusable historical event candles are not aligned")
            if item.get("product") is not None:
                contract_from_payload(item["product"], "BTCUSD")
            events.append(
                {
                    **window(item["label"], day, item["category"], item.get("reference")),
                    "observed": True,
                    "source": reusable["source"],
                    "license": reusable["license"],
                    "playable": item.get("product") is not None,
                    "product": item.get("product"),
                }
            )
    return archive.get("source", tape.source_endpoint), [
        *events,
        window("Strongest up day", bullish, "Bullish trend"),
        window("Narrowest trading range", sideways, "Consolidation"),
        window("Largest two-way swing", swing, "Volatile swing"),
    ]


def scenario_replay(
    tape: Recording,
    window: dict[str, Any],
    capital: float,
    strategy: str,
    *,
    trim_at: int | None = None,
) -> dict[str, Any]:
    if not window["playable"]:
        raise DeskError(422, "scenario_contract_metadata_unavailable")
    rule, config, _ = resolve(strategy, {"initial_capital": capital})
    if rule.spec.instrument != "BTCUSD":
        raise DeskError(422, "scenario_instrument_not_available")
    bars: list[Candle] = window["bars"]
    warmup = rule.spec.warmup_bars
    if warmup >= len(bars) - 1:
        raise DeskError(422, "scenario_warmup_unavailable")
    for bar in bars[:warmup]:
        rule.evaluate(bar.close, False)
    contract = (
        contract_from_payload(window["product"], "BTCUSD")
        if window.get("product") is not None
        else tape.contracts["BTCUSD"]
    )
    execution = Execution(config, contract, Account(capital), [], [], [], [])
    frames = []
    previous = None
    intervention = None
    for bar in bars[warmup:]:
        mark = execution.observe(bar, STEP, previous, rule)
        previous = float(mark["equity"])
        close = bar.ts + STEP
        frames.append(
            {
                "time": close,
                "close": bar.close,
                "equity": previous,
                "contracts": mark["contracts"],
            }
        )
        if close == trim_at and close < window["end"] and execution.pending is None:
            lot = execution.contract.lot
            quantity = execution.account.contracts // (2 * lot) * lot
            if quantity:
                execution.queue(close, bar.ts, "sell", previous)
                order = execution.orders[-1]
                order["reduce_contracts"] = quantity
                intervention = order
    return {
        "simulated": True,
        "observed": window["observed"],
        "scenario": window["checksum"],
        "strategy": strategy,
        "start": bars[warmup].ts,
        "end": window["end"],
        "warmup_bars": warmup,
        "frames": frames,
        "fills": execution.fills,
        "costs": execution.account.fees + execution.account.slippage,
        "intervention": {
            "decision_at": trim_at,
            "order": intervention,
            "fill": next(
                (
                    f
                    for f in execution.fills
                    if intervention and f["order_id"] == intervention["id"]
                ),
                None,
            ),
        }
        if trim_at is not None
        else None,
    }


def scenario_portfolio(
    tape: Recording,
    window: dict[str, Any],
    capital: float,
    strategy: str,
    second: str | None,
    *,
    trim_at: int | None = None,
) -> dict[str, Any]:
    if second is None:
        return scenario_replay(tape, window, capital, strategy, trim_at=trim_at)
    if strategy == second or capital < 2:
        raise DeskError(422, "invalid_scenario_portfolio")
    baseline = [scenario_replay(tape, window, capital / 2, key) for key in (strategy, second)]
    if trim_at is not None:
        eligible = all(
            any(frame["time"] == trim_at and frame["contracts"] >= 2 for frame in run["frames"])
            for run in baseline
        )
        if not eligible:
            raise DeskError(409, "scenario_collision_required")
        runs = [
            scenario_replay(tape, window, capital / 2, key, trim_at=trim_at)
            for key in (strategy, second)
        ]
    else:
        runs = baseline
    left, right = [{frame["time"]: frame for frame in run["frames"]} for run in runs]
    frames = [
        {
            "time": ts,
            "close": left[ts]["close"],
            "equity": left[ts]["equity"] + right[ts]["equity"],
            "contracts": left[ts]["contracts"] + right[ts]["contracts"],
            "strategies": {strategy: left[ts]["contracts"], second: right[ts]["contracts"]},
        }
        for ts in sorted(left.keys() & right.keys())
    ]
    fills = sorted(
        ({**fill, "strategy": run["strategy"]} for run in runs for fill in run["fills"]),
        key=lambda fill: fill["ts"],
    )
    return {
        **runs[0],
        "second_strategy": second,
        "start": max(run["start"] for run in runs),
        "warmup_bars": max(run["warmup_bars"] for run in runs),
        "frames": frames,
        "fills": fills,
        "costs": sum(run["costs"] for run in runs),
        "interventions": [
            {**run["intervention"], "strategy": run["strategy"]}
            for run in runs
            if run["intervention"] is not None
        ],
        "strategy_results": [
            {"strategy": run["strategy"], "pnl": run["frames"][-1]["equity"] - capital / 2}
            for run in runs
        ],
    }


class ScenarioReplayInput(BaseModel):
    checksum: str = Field(pattern=r"^[a-f0-9]{64}$")
    strategy: str
    second_strategy: str | None = None
    capital: float = Field(ge=1, le=50000, allow_inf_nan=False)


class ScenarioExperimentInput(ScenarioReplayInput):
    decision_at: int
    approved: Literal[True]


def compare_regimes(tape: Recording, left: str, right: str, capital: float) -> list[dict[str, Any]]:
    _, windows = scenario_windows(tape)
    rows = []
    for item in windows:
        if not item["playable"]:
            continue
        first, second = [
            scenario_replay(tape, item, capital, strategy) for strategy in (left, right)
        ]
        samples = []
        exposures = []
        for run in (first, second):
            samples.append(
                {
                    end["time"]: end["equity"] / start["equity"] - 1
                    for start, end in pairwise(run["frames"])
                    if start["equity"] > 0
                }
            )
            exposures.append(
                {end["time"] for start, end in pairwise(run["frames"]) if start["contracts"] > 0}
            )
        a, b = samples
        aligned = sorted(a.keys() & b.keys())
        overlap = [ts for ts in aligned if ts in exposures[0] and ts in exposures[1]]
        rows.append(
            {
                "label": item["label"],
                "category": item["category"],
                "rho": asdict(
                    coefficient([a[t] for t in overlap], [b[t] for t in overlap], "pearson")
                ),
                "aligned": asdict(
                    coefficient([a[t] for t in aligned], [b[t] for t in aligned], "pearson")
                ),
                "joint_loss_frequency": (
                    sum(a[t] < 0 and b[t] < 0 for t in aligned) / len(aligned) if aligned else None
                ),
                "source": item["source"],
                "start": item["start"],
                "end": item["end"],
                "interval_seconds": STEP,
                "left_costs": first["costs"],
                "right_costs": second["costs"],
                "left_pnl": first["frames"][-1]["equity"] - capital,
                "right_pnl": second["frames"][-1]["equity"] - capital,
            }
        )
    return rows


def experience_router(
    paper: ExperienceDesk,
    *,
    live: PaperDesk | None = None,
    live_frame: Callable[[], dict[str, Any]] | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/experience")

    synthetic = Recording(synthetic=True)
    ledger = live if live_frame is not None and live is not None else paper

    def read_snapshot(db: sqlite3.Connection) -> PaperBook:
        return read_book(db, int(datetime.now(UTC).timestamp()) if live_frame else 0)

    def lab_tape(environment: str) -> Recording:
        return synthetic if environment == "synthetic" else paper.tape

    @router.get("/historical-library")
    def historical_library(
        environment: Literal["synthetic", "configured"] = "configured",
    ) -> dict[str, Any]:
        tape = lab_tape(environment)
        source, windows = scenario_windows(tape)
        return {
            "simulated": True,
            "observed": not tape.synthetic,
            "source": source,
            "items": [
                {k: v for k, v in item.items() if k not in ("bars", "product")} for item in windows
            ],
        }

    @router.post("/historical-library/replay")
    def replay_scenario(
        body: ScenarioReplayInput, environment: Literal["synthetic", "configured"] = "configured"
    ) -> dict[str, Any]:
        tape = lab_tape(environment)
        _, windows = scenario_windows(tape)
        for item in windows:
            if item["checksum"] == body.checksum:
                return scenario_portfolio(
                    tape, item, body.capital, body.strategy, body.second_strategy
                )
        raise DeskError(404, "historical_scenario_not_found")

    @router.get("/historical-library/compare")
    def compare_scenarios(
        left: str, right: str, environment: Literal["synthetic", "configured"] = "configured"
    ) -> dict[str, Any]:
        tape = lab_tape(environment)
        return {
            "simulated": True,
            "observed": not tape.synthetic,
            "items": compare_regimes(tape, left, right, 10000),
        }

    @router.post("/historical-library/experiment")
    def experiment(
        body: ScenarioExperimentInput,
        environment: Literal["synthetic", "configured"] = "configured",
    ) -> dict[str, Any]:
        tape = lab_tape(environment)
        _, windows = scenario_windows(tape)
        item = next((row for row in windows if row["checksum"] == body.checksum), None)
        if item is None:
            raise DeskError(404, "historical_scenario_not_found")
        off = scenario_portfolio(tape, item, body.capital, body.strategy, body.second_strategy)
        if not any(frame["time"] == body.decision_at for frame in off["frames"][:-1]):
            raise DeskError(422, "scenario_decision_time_unavailable")
        on = scenario_portfolio(
            tape, item, body.capital, body.strategy, body.second_strategy, trim_at=body.decision_at
        )
        # Keep historical receipts intact. Legacy paired receipts used a single-strategy ON arm.
        namespace = "scenario-portfolio-v2" if body.second_strategy else "scenario-experiment"
        receipt_id = integrity([namespace, body.model_dump()])
        receipt = {
            "simulated": True,
            "id": receipt_id,
            "decision": body.model_dump(),
            "on": on,
            "off": off,
            "equity_difference": on["frames"][-1]["equity"] - off["frames"][-1]["equity"],
            "cost_difference": on["costs"] - off["costs"],
        }
        with ledger.store.open(write=True) as db:
            db.execute(
                "INSERT OR IGNORE INTO scenario_experiments VALUES (?,?)",
                (receipt_id, dump(receipt)),
            )
            saved = db.execute(
                "SELECT body FROM scenario_experiments WHERE id=?", (receipt_id,)
            ).fetchone()
        result: dict[str, Any] = json.loads(saved["body"])
        return result

    @router.post("/indicator-preview")
    def indicator_preview(config: CustomConfig) -> dict[str, Any]:
        rule = CustomRule("preview", "draft", config)
        bars = paper.tape.bars[config.instrument][: (paper.tape.opening - paper.tape.start) // STEP]
        rows = []
        for index, bar in enumerate(bars):
            previous = rule.previous
            rule.evaluate(bar.close, False)
            if index >= len(bars) - 96:
                rows.append(
                    {
                        "ts": bar.ts,
                        "values": rule.previous,
                        "entry": rule.eligible(config.entry, rule.previous, previous),
                        "exit": rule.eligible(config.exit, rule.previous, previous),
                    }
                )
        return {"simulated": True, "rows": rows}

    router.get("/market")(live_frame or paper.frame)

    @router.post("/control")
    def control(body: Control) -> dict[str, Any] | None:
        session = paper.session()
        assert session is not None
        return paper.control_session(body.action, session["id"], None, 1, body.speed)

    @router.post("/reset")
    def reset(request: Request) -> dict[str, Any]:
        """Start a fresh simulated paper book while retaining strategy definitions and receipts."""
        with request.app.state.desk.lock, ledger.store.open(write=True) as db:
            row = current_session(db)
            assert row is not None
            if row["execution_mode"] != MODE or row["start"] != paper.tape.opening - STEP:
                raise DeskError(409, "paper_session_required")
            key = uuid4().hex
            db.execute(
                """INSERT INTO paper_sessions
                   (id,start,end,cursor,status,speed,datasets,contracts,execution_mode)
                   VALUES (?,?,?,?,'paused',1,?,?,?)""",
                (
                    key,
                    row["start"],
                    row["end"],
                    row["start"],
                    row["datasets"],
                    row["contracts"],
                    MODE,
                ),
            )
            for table in (
                "paper_fills",
                "paper_orders",
                "paper_signals",
                "paper_marks",
                "paper_lifecycle",
                "paper_webhook_events",
                "paper_instances",
                "paper_subscriptions",
                "paper_manual_positions",
                "paper_manual_fills",
                "paper_account_marks",
            ):
                db.execute(f"DELETE FROM {table}")
            db.execute("UPDATE paper_sessions SET status='archived' WHERE id=?", (row["id"],))
            db.execute(
                "UPDATE paper_accounts SET session_id=?, unallocated=initial WHERE id=?",
                (key, ACCOUNT_ID),
            )
            fresh = current_session(db)
            assert fresh is not None
            paper.advance(db, fresh, 1)
            return {"simulated": True, "session_id": key}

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
                    "max_drawdown": run["metrics"]["max_drawdown"],
                }
            )
        return {
            "simulated": True,
            "items": items,
            "start": paper.tape.start,
            "end": paper.tape.opening,
        }

    @lru_cache(maxsize=24)
    def live_sample(strategy_id: str, version: str, config_json: str) -> dict[str, Any]:
        assert live is not None
        with live.store.open() as db:
            rule, config = saved_rule(db, strategy_id, version, json.loads(config_json))
        symbol = rule.spec.instrument
        return execute(
            paper.tape.bars[symbol][: (paper.tape.opening - paper.tape.start) // STEP],
            paper.tape.contracts[symbol],
            config,
            paper.tape.source_endpoint,
            strategy=rule,
        )

    @router.get("/relationships")
    def relationships(
        method: Method = "pearson",
        window: int = Query(30, ge=30, le=168),
        left: str | None = None,
        right: str | None = None,
        minutes: Literal["5", "15", "60"] = "60",
        days: int = Query(7, ge=1, le=7),
        live_portfolio: bool = False,
    ) -> dict[str, Any]:
        live_portfolio = (live_portfolio or live_frame is not None) and live is not None
        source = live if live_portfolio and live is not None else paper
        samples = {}
        with source.store.open() as db:
            session = current_session(db)
            rows = [
                r
                for r in instance_rows(db)
                if (
                    paper.bounded_replay
                    and session is not None
                    and r["session_id"] == session["id"]
                )
                or (not r["released"] and r["status"] in ("running", "paused", "stopping"))
            ]
            if left is not None or right is not None:
                rows = [r for r in rows if r["id"] in (left, right)]
            if paper.bounded_replay:
                for r in rows:
                    samples[r["id"]] = [
                        mark(json.loads(point["body"]))
                        for point in db.execute(
                            "SELECT body FROM paper_marks WHERE instance_id=? ORDER BY ts",
                            (r["id"],),
                        )
                    ]
                end = session["cursor"] if session else paper.tape.opening
            else:
                end = paper.tape.opening
        if not paper.bounded_replay:
            for r in rows:
                if live_portfolio:
                    if paper.tape.synthetic:
                        samples[r["id"]] = []
                        continue
                    run = live_sample(r["strategy_id"], r["version"], r["config"])
                else:
                    run = paper.sample(r["strategy_id"], r["version"], json.loads(r["config"]))
                samples[r["id"]] = [mark(m) for m in run["equity"]]
        frequency = int(minutes) * 60
        start = (
            max(paper.tape.opening, end - days * DAY) if paper.bounded_replay else end - days * DAY
        )
        returns = {
            key: {ts: r for ts, r in aggregate(values, frequency).items() if ts > start}
            for key, values in samples.items()
        }
        pairs = []
        for a, b in combinations(returns, 2):
            aligned = align(returns[a], returns[b])
            rho = coefficient([x for _, x, _ in aligned], [y for _, _, y in aligned], method)
            pair = {"left": a, "right": b, **asdict(rho)}
            if left and right:
                pair["equity"] = normalized_equity(
                    aligned, {m.ts: m for m in samples[a]}, {m.ts: m for m in samples[b]}
                )
                pair["rolling"] = rolling(aligned, method, window, frequency)
                pair["returns"] = aligned
                both_down = [(x, y) for _, x, y in aligned if x < 0 and y < 0]
                pair["joint_losses"] = len(both_down)
                pair["downside"] = asdict(
                    coefficient([x for x, _ in both_down], [y for _, y in both_down], method)
                )
            pairs.append(pair)
        return {
            "simulated": True,
            "pairs": pairs,
            "start": start,
            "end": end,
            "method": method,
            "window": window,
        }

    @router.get("/analytics")
    def analytics() -> dict[str, Any]:
        with ledger.store.open() as db:
            book = read_snapshot(db)
            if book.market is None:
                return {"distribution": [], "count": 0}
            risk = assess(book, book.positions)
            losses = risk.context.pnl.losses()
            low, high = float(min(losses)), float(max(losses))
            width = (high - low) / 28 if high > low else 1.0
            bins: list[list[int]] = [[0, 0] for _ in range(28)]
            tail = set(sorted(range(len(losses)), key=lambda i: losses[i])[-risk.tail_size :])
            for i, loss in enumerate(losses):
                index = min(27, int((loss - low) / width))
                bins[index][int(i in tail)] += 1
            return {
                "simulated": True,
                "snapshot_id": book.revision,
                "count": len(losses),
                "distribution": [
                    {"start": low + i * width, "body": n, "tail": t}
                    for i, (n, t) in enumerate(bins)
                ],
            }

    @router.get("/research")
    def research() -> dict[str, Any]:
        with ledger.store.open() as db:
            rows = [dict(r) for r in instance_rows(db) if not r["released"]]
        items = []
        for row in rows:
            run = paper.sample(row["strategy_id"], row["version"], json.loads(row["config"]))
            series = run["equity"]
            hourly = list(aggregate([mark(m) for m in series], HOUR).values())
            deviation = stdev(hourly) if len(hourly) >= 30 else None
            items.append(
                {
                    "id": row["id"],
                    "metrics": run["metrics"],
                    "returns": hourly,
                    "volatility": deviation,
                    "sharpe": mean(hourly) / deviation if deviation else None,
                    "equity": [
                        {"ts": m["ts"], "value": 100 * m["equity"] / series[0]["equity"]}
                        for m in thin(series, 96)
                    ],
                }
            )
        return {
            "simulated": True,
            "items": items,
            "start": paper.tape.start,
            "end": paper.tape.opening,
        }

    @router.get("/guardian")
    def guardian(full_history: bool = False) -> dict[str, Any]:
        with ledger.store.open() as db:
            book = read_snapshot(db)
            key = book.session["id"] if book.session else None
            strategies = [
                instance_view(r)
                for r in instance_rows(db)
                if not r["released"] or (paper.bounded_replay and r["session_id"] == key)
            ]
            marks = db.execute(
                """SELECT ts, CAST(json_extract(body, '$.equity') AS REAL) equity
                   FROM paper_account_marks WHERE session_id=? ORDER BY ts DESC LIMIT 8640""",
                (key,),
            ).fetchall()
            earlier_peak = db.execute(
                """SELECT MAX(json_extract(body,'$.equity')) FROM paper_account_marks
                   WHERE session_id=? AND ts<?""",
                (key, marks[-1]["ts"] if marks else 0),
            ).fetchone()[0]
            events = [
                dict(r)
                for r in db.execute(
                    """SELECT * FROM (
                   SELECT 'lifecycle-' || e.seq id, e.ts ts, i.id strategy,
                          CASE WHEN e.action='start' THEN 'Activated strategy'
                               ELSE 'Approved reduction and paused entries' END description
                   FROM paper_lifecycle e JOIN paper_instances i ON i.id=e.instance_id
                   WHERE i.session_id=? AND e.action IN ('start','guardian_reduce')
                   UNION ALL
                   SELECT f.instance_id || '-' || f.order_id, json_extract(f.body,'$.ts'),
                          f.instance_id, printf('%s %d contracts at $%.2f',
                          CASE WHEN json_extract(f.body,'$.side')='buy'
                          THEN 'Bought' ELSE 'Sold' END, json_extract(f.body,'$.contracts'),
                          json_extract(f.body,'$.price'))
                   FROM paper_fills f JOIN paper_instances i ON i.id=f.instance_id
                   WHERE i.session_id=?
                   UNION ALL
                   SELECT request_id,json_extract(body,'$.ts'),'MANUAL','Filled manual trade'
                   FROM paper_manual_fills WHERE session_id=?
                   ) ORDER BY ts DESC,id DESC LIMIT ?""",
                    (key, key, key, -1 if full_history else 8),
                )
            ]
            peak = max(book.account["initial_capital"], earlier_peak or 0)
            curve = []
            for row in reversed(marks):
                peak = max(peak, row["equity"])
                curve.append(
                    {
                        "ts": row["ts"],
                        "equity": row["equity"],
                        "drawdown": (peak - row["equity"]) / peak,
                    }
                )
            names = {r["id"]: json.loads(r["definition"])["name"] for r in instance_rows(db)}
            names["MANUAL"] = "Manual trades"
            positions = [
                (p["strategy_instance_id"], p["instrument"], p["notional"])
                for p in book.account["positions"]
            ]
            return {
                **risk_view(book),
                "down_shocks": {
                    symbol: sum(fixed_shock(positions, symbol, -0.1).values()) for symbol in SYMBOLS
                },
                "instances": strategies,
                "names": names,
                "curve": [*thin(curve[:-288], 360), *curve[-288:]],
                "events": events,
            }

    @router.get("/shock-presets")
    def shock_presets() -> dict[str, Any]:
        presets = {}
        for symbol in SYMBOLS:
            bars = paper.tape.bars[symbol]
            days = [
                (b.ts, bars[i + DAY // STEP - 1].close / b.open - 1)
                for i, b in enumerate(bars)
                if b.ts % DAY == 0 and i + DAY // STEP <= len(bars)
            ]
            presets[symbol] = min(days, key=lambda day: day[1])
        return {"simulated": True, "presets": presets}

    @router.get("/historical-stress")
    def historical_stress(day: int = Query(ge=0)) -> dict[str, Any]:
        if day % DAY or day < paper.tape.start or day + DAY > paper.tape.end:
            raise DeskError(422, "invalid_recorded_day")
        with ledger.store.open() as db:
            rows = [
                r
                for r in instance_rows(db)
                if not r["released"] and r["status"] in ("running", "paused", "stopping")
            ]
            prepared = [
                (r["id"], *saved_rule(db, r["strategy_id"], r["version"], json.loads(r["config"])))
                for r in rows
            ]
        results: dict[str, float | None] = {}
        for key, rule, config in prepared:
            bars = paper.tape.bars[rule.spec.instrument]
            end = (day + DAY - paper.tape.start) // STEP
            if end <= rule.spec.warmup_bars:
                results[key] = None
                continue
            run = execute(
                bars[:end],
                paper.tape.contracts[rule.spec.instrument],
                config,
                "delta-historical-stress",
                strategy=rule,
            )
            prior = (
                run["equity"][end - DAY // STEP - 1]["equity"]
                if day > paper.tape.start
                else config.initial_capital
            )
            results[key] = run["equity"][-1]["equity"] - prior
        return {"simulated": True, "day": day, "rows": results}

    @router.get("/shock")
    def shock(
        symbol: Literal["BTCUSD", "ETHUSD"],
        move: float = Query(ge=-1, le=1),
        kind: ReductionKind | None = None,
        revision: str | None = None,
        percent: int | None = Query(None, ge=1, le=100),
        target: str | None = None,
        second_move: float | None = Query(None, ge=-1, le=1),
    ) -> dict[str, Any]:
        with ledger.store.open() as db:
            book = read_snapshot(db)
            positions = [
                (p["strategy_instance_id"], p["instrument"], p["notional"])
                for p in book.account["positions"]
            ]
            moves = {symbol: move}
            if second_move is not None:
                moves["ETHUSD" if symbol == "BTCUSD" else "BTCUSD"] = second_move

            def shock_rows(items: list[tuple[str, str, float]]) -> dict[str, float]:
                combined: dict[str, float] = {}
                for asset, change in moves.items():
                    for key, pnl in fixed_shock(items, asset, change).items():
                        combined[key] = combined.get(key, 0.0) + pnl
                return combined

            rows = shock_rows(positions)
            pnl = sum(rows.values())
            mitigated = None
            if kind is not None:
                if revision != book.revision:
                    raise DeskError(409, "snapshot_changed")
                suggestion = estimate_cut(db, book, kind, percent, target)
                if suggestion and suggestion["after"] < suggestion["before"]:
                    trimmed = [
                        (
                            p["strategy_instance_id"],
                            p["instrument"],
                            p["notional"]
                            * (
                                p["contracts"]
                                - suggestion["cuts"].get(p["strategy_instance_id"], 0)
                            )
                            / p["contracts"],
                        )
                        for p in book.account["positions"]
                        if p["contracts"]
                    ]
                    mitigated = sum(shock_rows(trimmed).values())
            return {
                "simulated": True,
                "as_of": book.session["cursor"] if book.session else None,
                "snapshot_id": book.revision,
                "pnl": pnl,
                "mitigated_pnl": mitigated,
                "mark": book.market.spot[book.contracts[symbol].underlying]
                if book.market
                else None,
                "rows": rows,
                "budget": book.budget,
                "exposure": sum(v for _, s, v in positions if s == symbol),
                "remaining_equity": book.account["equity"] + pnl,
            }

    @router.post("/fit")
    def fit_candidate(body: CandidateFit) -> dict[str, Any]:
        values = {**body.config, "initial_capital": body.capital}
        with ledger.store.open() as db:
            rule, config = saved_rule(db, body.strategy_id, body.version, values)
            book = read_snapshot(db)
            active = [
                r
                for r in instance_rows(db)
                if not r["released"] and r["status"] in ("running", "paused", "stopping")
            ]
        base = assess(book, book.positions) if book.market and not book.unavailable else None
        fit = marketplace_fit(book, rule.spec.instrument, config, base)
        if fit["status"] != "estimated":
            return fit
        current: dict[str, float] = {}
        for position in book.account["positions"]:
            symbol = position["instrument"]
            current[symbol] = current.get(symbol, 0) + position["notional"]
        proposed = {**current}
        symbol = rule.spec.instrument
        proposed[symbol] = proposed.get(symbol, 0) + fit["notional"]
        candidate = paper.sample(body.strategy_id, body.version, values)
        candidate_returns = aggregate([mark(m) for m in candidate["equity"]], HOUR)
        relationships = []
        equity = []
        for row in active:
            run = paper.sample(row["strategy_id"], row["version"], json.loads(row["config"]))
            equity.append({m["ts"]: m["equity"] for m in run["equity"] if m["ts"] % HOUR == 0})
            baseline = aggregate([mark(m) for m in run["equity"]], HOUR)
            paired = align(baseline, candidate_returns)
            rho = coefficient([x for _, x, _ in paired], [y for _, _, y in paired], "pearson")
            relationships.append({"name": json.loads(row["definition"])["name"], **asdict(rho)})
        reserved = sum(row["initial"] for row in active)
        base_cash = max(0.0, book.account["initial_capital"] - reserved)
        before_vol, _ = hourly_book_volatility(equity, base_cash, HOUR)
        after_vol, count = hourly_book_volatility(
            [*equity, {m["ts"]: m["equity"] for m in candidate["equity"] if m["ts"] % HOUR == 0}],
            max(0.0, base_cash - body.capital),
            HOUR,
        )
        return {
            **fit,
            "composition": {"current": current, "proposed": proposed},
            "historical_relationships": relationships,
            "hourly_volatility": {"before": before_vol, "after": after_vol, "count": count},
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
                book = read_snapshot(db)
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

    def estimate_cut(
        db: sqlite3.Connection,
        book: PaperBook,
        kind: ReductionKind,
        percent: int | None = None,
        target: str | None = None,
    ) -> dict[str, Any] | None:
        if target in ("auto", "concentration"):
            gross = sorted(
                (p for p in book.account["positions"] if p.get("strategy_id") != "MANUAL"),
                key=lambda p: (-abs(p["notional"]), p["strategy_instance_id"]),
            )
            candidates = [p["strategy_instance_id"] for p in gross[:6]]
            if percent != 100:
                candidates.append(None)
            quotes = [
                quote
                for candidate in candidates
                if (quote := estimate_cut(db, book, kind, percent, candidate)) is not None
            ]
            if not quotes:
                return None
            within = [q for q in quotes if q["after"] <= book.budget]
            best = (
                min(within, key=lambda q: (len(q["cuts"]), q["estimated_cost"], q["after"]))
                if within
                else min(quotes, key=lambda q: (q["after"], q["estimated_cost"]))
            )
            if target == "concentration":
                best = min(
                    within or quotes,
                    key=lambda q: (q["largest_asset_after"], q["after"], q["estimated_cost"]),
                )
            return {**best, "target": target}
        group = (
            target.removeprefix("group:").split(",")
            if target and target.startswith("group:")
            else []
        )
        suggestion = proposal(
            book,
            trigger=True,
            indicative=True,
            target=target if not group else None,
            eligible_ids=set(group) if group else None,
            fraction=percent / 100 if percent is not None else (1 if kind == "close" else 0.5),
        )
        if suggestion and suggestion["after"] < suggestion["before"]:
            assert book.market is not None
            exposure = 0.0
            costs = 0.0
            by_asset: dict[str, float] = {}
            for p in book.account["positions"]:
                by_asset[p["instrument"]] = by_asset.get(p["instrument"], 0) + abs(p["notional"])
            for position in book.positions:
                key = position.strategy_id
                if key not in suggestion["cuts"]:
                    continue
                contract = book.contracts[position.instrument.symbol]
                item = next(r for r in instance_rows(db) if r["id"] == key)
                _, config = saved_rule(
                    db, item["strategy_id"], item["version"], json.loads(item["config"])
                )
                mark_price = book.market.spot[contract.underlying]
                units = suggestion["cuts"][key] * contract.multiplier
                price = fill_price(mark_price, contract.tick, "sell", config.slippage_bps)
                exposure += units * mark_price
                by_asset[contract.symbol] -= units * mark_price
                costs += units * (abs(price - mark_price) + price * config.fee_bps / 10000)
            gross = sum(abs(p["notional"]) for p in book.account["positions"])
            suggestion.update(
                gross_before=gross,
                gross_after=gross - exposure,
                estimated_cost=costs,
                kind=kind,
                percent=percent,
                target=target,
                net_before=sum(p["notional"] for p in book.account["positions"]),
                net_after=sum(p["notional"] for p in book.account["positions"]) - exposure,
                market_as_of=book.session["cursor"] if book.session else None,
                marks={k: book.market.spot[c.underlying] for k, c in book.contracts.items()},
                limit=book.budget,
                largest_asset_after=max(0.0, *by_asset.values()),
            )
            suggestion["reason"] = (
                "Estimated tail loss exceeded the configured limit."
                if suggestion["before"] > book.budget
                else "Operator explored a reduction while the estimate was within the limit."
            )
        else:
            suggestion = None
        return suggestion

    @router.get("/reduction/options")
    def options() -> dict[str, Any]:
        with ledger.store.open() as db:
            book = read_snapshot(db)
            kinds: tuple[ReductionKind, ...] = ("trim", "close")
            return {
                "simulated": True,
                "snapshot_id": book.revision,
                "as_of": book.session["cursor"] if book.session else None,
                "options": [s for kind in kinds if (s := estimate_cut(db, book, kind))],
            }

    @router.get("/reduction/quote")
    def quote(
        revision: str,
        percent: int = Query(ge=1, le=100),
        target: str | None = None,
    ) -> dict[str, Any]:
        with ledger.store.open() as db:
            book = read_snapshot(db)
            if (
                revision != book.revision
                or not book.session
                or (live_frame is None and book.session["status"] != "paused")
                or (live_frame is not None and book.unavailable is not None)
            ):
                raise DeskError(409, "snapshot_changed")
            return {
                "simulated": True,
                "suggestion": estimate_cut(db, book, "trim", percent, target),
            }

    @router.post("/reduction/preview")
    def preview(
        request: Request,
        kind: ReductionKind = "trim",
        percent: int | None = Query(None, ge=1, le=100),
        target: str | None = None,
    ) -> dict[str, Any]:
        with request.app.state.desk.lock, ledger.store.open(write=True) as db:
            row = current_session(db)
            assert row is not None
            if paper.bounded_replay and row["status"] == "completed":
                raise DeskError(409, "rehearsal_completed")
            db.execute("UPDATE paper_sessions SET status='paused' WHERE id=?", (row["id"],))
            suggestion = estimate_cut(db, read_snapshot(db), kind, percent, target)
            return {"simulated": True, "suggestion": suggestion}

    @router.post("/reduction/approve")
    def approve(body: Reduction, request: Request) -> dict[str, Any]:
        desk = request.app.state.desk
        with desk.lock, ledger.store.open(write=True) as db:
            prior = db.execute(
                "SELECT body FROM experience_decisions WHERE id=?", (body.snapshot_id,)
            ).fetchone()
            if prior:
                receipt = dict(json.loads(prior[0]))
                if (receipt.get("kind", "trim"), receipt.get("percent"), receipt.get("target")) != (
                    body.kind,
                    body.percent,
                    body.target,
                ):
                    raise DeskError(409, "snapshot_changed")
                return receipt
            if desk.settings["kill_switch"]:
                raise DeskError(409, "kill_switch")
            book = read_snapshot(db)
            if (
                book.revision != body.snapshot_id
                or not book.session
                or book.session["status"] != "paused"
            ):
                raise DeskError(409, "snapshot_changed")
            suggestion = estimate_cut(db, book, body.kind, body.percent, body.target)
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
            settled = read_snapshot(db)
            events = [
                dict(json.loads(f[0]), strategy=order[0])
                for order, f in zip(orders, fills, strict=True)
            ]
            result = {
                "proposal": suggestion,
                "percent": body.percent,
                "target": body.target,
                "entries_paused": list(suggestion["cuts"]),
                "executed_at": settled.session["cursor"] if settled.session else None,
                "actual_cost": sum(f["fee"] + f["slippage_cost"] for f in events),
                "actual_net": sum(p["notional"] for p in settled.account["positions"]),
                "actual_es": assess(settled, settled.positions).report.es95,
                "actual_gross": sum(abs(p["notional"]) for p in settled.account["positions"]),
                "simulated": True,
                "fills": events,
                "kind": body.kind,
                "snapshot_id": body.snapshot_id,
            }
            db.execute(
                "INSERT INTO experience_decisions VALUES (?,?)", (body.snapshot_id, dump(result))
            )
            return result

    @router.get("/reduction/audit")
    def audit() -> dict[str, Any]:
        with ledger.store.open() as db:
            if live_frame is not None:
                return {"simulated": True, "items": []}
            return {
                "simulated": True,
                "items": [
                    json.loads(row[0])
                    for row in db.execute(
                        "SELECT body FROM experience_decisions ORDER BY rowid DESC"
                    )
                ],
            }

    if live_frame is not None:
        allowed = {
            "/experience/market",
            "/experience/guardian",
            "/experience/relationships",
            "/experience/analytics",
            "/experience/research",
            "/experience/shock",
            "/experience/shock-presets",
            "/experience/historical-stress",
            "/experience/reduction/options",
            "/experience/reduction/quote",
            "/experience/reduction/audit",
        }
        router.routes[:] = [
            route for route in router.routes if getattr(route, "path", None) in allowed
        ]
    return router
