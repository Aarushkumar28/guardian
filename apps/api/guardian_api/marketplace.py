"""Local marketplace and persisted historical backtest endpoints."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from guardian_api.backtest import ExecutionConfig, StrategyRule, execute, run_identity
from guardian_api.desk import DeskError
from guardian_api.market_data import (
    Candle,
    Contract,
    HistoryWindow,
    MarketStore,
    dataset_identity,
    integrity,
)
from guardian_api.strategy_registry import definitions, resolve, strategy_ids

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
SPARKLINE_LIMIT = 90
RUN_SERIES = ("equity", "signals", "orders", "fills", "trades")


class BacktestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    dataset_id: Digest
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, ge=0)
    config: dict[str, Any] = Field(default_factory=dict)


def backtestable(report: dict[str, Any]) -> bool:
    return (
        report["expected"] > 0
        and not report["missing"]
        and not report["validation_failures"]
        and report["observations"] == report["expected"]
    )


def load_run(store: MarketStore, run_id: str) -> dict[str, Any]:
    if store.path.is_file():
        with closing(store.connect(read_only=True)) as db:
            row = db.execute("SELECT body FROM backtests WHERE id=?", (run_id,)).fetchone()
        if row:
            body: dict[str, Any] = json.loads(gzip.decompress(row[0]))
            return body
    raise DeskError(404, "backtest_not_found")


def run_summary(run: dict[str, Any]) -> dict[str, Any]:
    return {
        **{name: value for name, value in run.items() if name not in RUN_SERIES},
        "counts": {name: len(run[name]) for name in RUN_SERIES},
    }


def verified_dataset(
    store: MarketStore,
    report: dict[str, Any],
) -> tuple[Contract, list[Candle]]:
    window = HistoryWindow(**report["request"])
    bars = store.bars(window, end=report["finalized_end"])
    contract = Contract(**report["contract"])
    checksum = dataset_identity(contract, window, report["finalized_end"], bars)
    identity = integrity(
        [
            checksum,
            report["duplicates"],
            report["validation_failures"],
            report["validation_examples"],
        ]
    )
    if identity != report["id"]:
        raise DeskError(409, "dataset_integrity_mismatch")
    return contract, bars


def equity_samples(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sample at most 90 evenly spaced closes, including both endpoints."""
    count = min(len(history), SPARKLINE_LIMIT)
    indexes = [index * (len(history) - 1) // max(1, count - 1) for index in range(count)]
    return [{"ts": history[i]["ts"], "equity": history[i]["equity"]} for i in indexes]


def latest_results(store: MarketStore) -> dict[str, Any]:
    """Read the last computed result for each listing, including Phase 1 runs."""
    results: dict[str, Any] = {}
    if store.path.is_file():
        with closing(store.connect(read_only=True)) as db:
            for (packed,) in db.execute("SELECT body FROM backtests ORDER BY rowid DESC"):
                run = json.loads(gzip.decompress(packed))
                if run["strategy_id"] in results or run["strategy_id"] not in strategy_ids():
                    continue
                results.setdefault(
                    run["strategy_id"],
                    {
                        "run_id": run["run_id"],
                        "start": run["start"],
                        "end": run["end"],
                        "total_return": run["metrics"]["total_return"],
                        "max_drawdown": run["metrics"]["max_drawdown"],
                        "dataset_id": run["dataset_id"],
                        "sparkline": equity_samples(run["equity"]),
                    },
                )
                if len(results) == len(strategy_ids()):
                    break
    return results


def start_backtest(
    store: MarketStore,
    request: BacktestRequest,
    strategy_id: str,
    prepared: tuple[StrategyRule, ExecutionConfig] | None = None,
) -> dict[str, Any]:
    report = store.dataset(request.dataset_id)
    if report is None:
        raise DeskError(404, "dataset_not_found")
    if not backtestable(report):
        raise DeskError(422, "incomplete_dataset")

    dataset_window = HistoryWindow(**report["request"])
    rule, config = prepared or resolve(strategy_id, request.config)[:2]
    if (dataset_window.symbol, dataset_window.resolution) != (
        rule.spec.instrument,
        rule.spec.resolution,
    ):
        raise DeskError(422, "incompatible_dataset")
    start = dataset_window.start if request.start is None else request.start
    end = report["finalized_end"] if request.end is None else request.end
    if start < dataset_window.start or end > report["finalized_end"]:
        raise DeskError(422, "invalid_backtest_range")
    try:
        selection = HistoryWindow(dataset_window.symbol, dataset_window.resolution, start, end)
    except ValueError as exc:
        raise DeskError(422, "invalid_backtest_range") from exc

    run_id = run_identity(request.dataset_id, config, spec=rule.spec, bounds=(start, end))
    try:
        return load_run(store, run_id)
    except DeskError as exc:
        if exc.code != "backtest_not_found":
            raise

    contract, all_bars = verified_dataset(store, report)
    bars = [c for c in all_bars if selection.start <= c.ts < selection.end]
    if len(bars) <= rule.spec.warmup_bars:
        raise DeskError(422, "insufficient_backtest_bars")
    run = execute(bars, contract, config, request.dataset_id, strategy=rule)
    data = gzip.compress(json.dumps(run, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    with closing(store.connect()) as db, db:
        db.execute("INSERT OR IGNORE INTO backtests VALUES (?, ?)", (run_id, data))
    return run


def marketplace_router(
    path: Path,
    subscribed: Callable[[], set[str]],
    owns_custom: Callable[[str, str], bool],
) -> APIRouter:
    routes = APIRouter(tags=["Marketplace backtests"])
    store = MarketStore(path)

    def visible_run(run_id: str) -> dict[str, Any]:
        run = load_run(store, run_id)
        if run["strategy"]["source_type"] == "custom" and not owns_custom(
            run["strategy_id"],
            run["strategy_version"],
        ):
            raise DeskError(404, "backtest_not_found")
        return run

    @routes.get("/marketplace")
    def catalogue() -> dict[str, Any]:
        results, ids = latest_results(store), subscribed()
        return {
            "simulated": True,
            "items": [
                {
                    **definition,
                    "backtest": results.get(definition["strategy_id"]),
                    "subscribed": definition["strategy_id"] in ids,
                }
                for definition in definitions()
            ],
        }

    @routes.get("/marketplace/datasets/{dataset_id}")
    def dataset_detail(dataset_id: Digest) -> dict[str, Any]:
        report = store.dataset(dataset_id)
        if report is None:
            raise DeskError(404, "dataset_not_found")
        return {"simulated": True, "dataset": report}

    @routes.get("/marketplace/{strategy_id}")
    def strategy_detail(strategy_id: str) -> dict[str, Any]:
        strategy = next(
            (item for item in definitions() if item["strategy_id"] == strategy_id), None
        )
        if strategy is None:
            raise DeskError(404, "marketplace_strategy_not_found")
        datasets = store.datasets(strategy["instrument"], strategy["resolution"])
        return {
            "simulated": True,
            "strategy": strategy,
            "defaults": strategy["default_parameters"],
            "fictional": True,
            "datasets": list(datasets),
            "backtest": latest_results(store).get(strategy_id),
        }

    @routes.post("/marketplace/{strategy_id}/backtests")
    def run_backtest(strategy_id: str, body: BacktestRequest) -> dict[str, Any]:
        return run_summary(start_backtest(store, body, strategy_id))

    @routes.get("/backtests/{run_id}")
    def backtest(run_id: Digest) -> dict[str, Any]:
        return run_summary(visible_run(run_id))

    @routes.get("/backtests/{run_id}/equity")
    def equity(run_id: Digest, stride: Annotated[int, Query(ge=1, le=10000)] = 1) -> dict[str, Any]:
        run = visible_run(run_id)
        history = run["equity"]
        selected = history[::stride]
        if selected[-1]["ts"] != history[-1]["ts"]:
            selected.append(history[-1])
        return {
            "simulated": True,
            "items": [
                {
                    **row,
                    "strategy_definition_id": run["strategy_id"],
                    "strategy_instance_id": None,
                    "subscription_id": None,
                    "execution_session_id": None,
                    "backtest_run_id": run_id,
                    "source_type": run["strategy"]["source_type"].upper(),
                    "instrument_ids": [run["instrument"]["symbol"]],
                    "sampling_interval": run["return_frequency"],
                    "allocated_capital": run["config"]["initial_capital"],
                    "external_cash_flow": 0,
                    "market_data_provenance": run["dataset_id"],
                }
                for row in selected
            ],
            "stride": stride,
            "return_frequency": run["return_frequency"],
            "return_interval_seconds": run["return_interval_seconds"],
            "data_source": run["data_source"],
            "dataset_id": run["dataset_id"],
            "strategy_id": run["strategy_id"],
            "strategy_version": run["strategy_version"],
            "run_id": run_id,
            "initial_capital": run["config"]["initial_capital"],
            "execution_mode": run["execution_mode"],
        }

    @routes.get("/backtests/{run_id}/trades")
    def trades(run_id: Digest) -> dict[str, Any]:
        run = visible_run(run_id)
        return {
            "simulated": True,
            "items": run["trades"],
            "fills": run["fills"],
            "signals": run["signals"],
            "orders": run["orders"],
            "run_id": run_id,
        }

    return routes
