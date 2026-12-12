"""Read-only strategy comparisons across historical runs and paper instances."""

from __future__ import annotations

import gzip
import json
import math
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from itertools import combinations_with_replacement
from typing import Annotated, Any, Literal

import numpy as np
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from guardian_api.desk import DeskError
from guardian_api.historical_paper import PaperDesk, instance_row, instance_rows, instance_view
from guardian_api.marketplace import backtestable, load_run, verified_dataset
from guardian_api.paper_storage import LIVE_MODE
from guardian_api.paper_storage import MODE as REPLAY_MODE
from guardian_risk.return_comparison import (
    Aligned,
    Coefficient,
    Method,
    ReturnBar,
    aggregate,
    align,
    coefficient,
    rolling,
)
from guardian_risk.strategy_fit import effective_bets

Mode = Literal["backtest", "paper", "live", "asset"]
MINIMUM = 30
BASE = 300
DAY = 86400
FREQUENCIES = {"5m": BASE, "1h": 3600, "1d": DAY}


class Analysis(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    mode: Mode
    ids: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        min_length=2, max_length=8
    )
    frequency: Literal["5m", "1h", "1d"] = "1h"
    days: Literal[7, 30, 90] | None = 30
    method: Method = "pearson"
    rolling_window: int = Field(default=24, ge=3, le=288)
    include_returns: bool = False


@dataclass(slots=True)
class Sample:
    metadata: dict[str, Any]
    bars: list[ReturnBar]
    costs: tuple[float, float] | None
    execution_version: int = 1


def mark(row: dict[str, Any]) -> ReturnBar:
    return ReturnBar(row["ts"], row["periodic_return"], row["equity"], row.get("exposure_notional"))


def historical_metadata(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": run["run_id"],
        "name": run["strategy"]["name"],
        "source": run["strategy"]["source_type"].upper(),
        "strategy_id": run["strategy_id"],
        "version": run["strategy_version"],
        "instrument": run["instrument"]["symbol"],
        "dataset_id": run["dataset_id"],
        "session_id": None,
        "start": run["start"],
        "end": run["end"],
        "available": run["metrics"]["return_observations"],
    }


def paper_metadata(row: sqlite3.Row, session: sqlite3.Row | None, count: int) -> dict[str, Any]:
    item = instance_view(row)
    return {
        "id": item["id"],
        "name": item["name"],
        "source": item["source_type"],
        "strategy_id": item["strategy_id"],
        "instance_id": item["strategy_instance_id"],
        "version": item["strategy_version"],
        "instrument": item["instrument"],
        "session_id": item["session_id"],
        "status": item["status"],
        "execution_mode": item["execution_mode"],
        "dataset_id": json.loads(session["datasets"])[item["instrument"]] if session else None,
        "start": None,
        "end": item["latest"]["ts"] if item["latest"] else None,
        "available": max(0, count - 1),
    }


def observed_asset(paper: PaperDesk, key: str) -> Sample:
    manifest = paper.market.dataset(key)
    if not manifest or not backtestable(manifest) or manifest["request"]["resolution"] != "5m":
        raise DeskError(404, "comparison_dataset_missing")
    contract, candles = verified_dataset(paper.market, manifest)
    values = [
        ReturnBar(
            candle.ts + BASE,
            candle.close / candles[idx - 1].close - 1 if idx else None,
            candle.close,
        )
        for idx, candle in enumerate(candles)
    ]
    return Sample(
        {
            "id": key,
            "name": contract.symbol,
            "source": "OBSERVED ASSET",
            "instrument": contract.symbol,
            "dataset_id": key,
            "session_id": None,
            "start": manifest["request"]["start"],
            "end": manifest["finalized_end"],
            "available": len(values) - 1,
        },
        values,
        None,
    )


def read_samples(paper: PaperDesk, mode: Mode, keys: list[str]) -> dict[str, Sample]:
    found = {}
    if mode in ("paper", "live"):
        # One read transaction pins the cursor for every series in a live-playback matrix.
        with paper.store.open() as db:
            for key in dict.fromkeys(keys):
                instance = instance_row(db, key)
                expected = LIVE_MODE if mode == "live" else REPLAY_MODE
                if (instance["execution_mode"] or REPLAY_MODE) != expected:
                    raise DeskError(422, "incompatible_execution_mode")
                session = db.execute(
                    "SELECT * FROM paper_sessions WHERE id=?",
                    (instance["session_id"],),
                ).fetchone()
                bars = [
                    mark(json.loads(row["body"]))
                    for row in db.execute(
                        "SELECT body FROM paper_marks WHERE instance_id=? ORDER BY ts",
                        (instance["id"],),
                    )
                ]
                config = json.loads(instance["config"])
                found[key] = Sample(
                    paper_metadata(instance, session, len(bars)),
                    bars,
                    (config["fee_bps"], config["slippage_bps"]),
                )
    elif mode == "backtest":
        for key in dict.fromkeys(keys):
            run = load_run(paper.market, key)
            if run["strategy"]["source_type"] == "custom" and not paper.owns_custom(
                run["strategy_id"],
                run["strategy_version"],
            ):
                raise DeskError(404, "backtest_not_found")
            if run["execution_mode"] != "historical_backtest" or run["return_frequency"] != "5m":
                raise DeskError(422, "incompatible_execution_mode")
            config = run["config"]
            found[key] = Sample(
                historical_metadata(run),
                [mark(row) for row in run["equity"]],
                (config["fee_bps"], config["slippage_bps"]),
                run.get("execution_version", 1),
            )
    else:
        found = {key: observed_asset(paper, key) for key in dict.fromkeys(keys)}
    return found


def compatibility(left: Sample, right: Sample, mode: Mode) -> str | None:
    a, b = left.metadata, right.metadata
    if mode in ("paper", "live"):
        if not a["session_id"] or not b["session_id"]:
            return "insufficient"
        if a["session_id"] != b["session_id"]:
            return "incompatible_market_session"
    if a["instrument"] == b["instrument"] and a["dataset_id"] != b["dataset_id"]:
        return "incompatible_dataset"
    if left.costs != right.costs or left.execution_version != right.execution_version:
        return "incompatible_execution_assumptions"
    return None


def window_rows(
    left: dict[int, float],
    right: dict[int, float],
    freq: int,
    days: int | None,
) -> tuple[list[Aligned], int, int | None, int | None]:
    if not left or not right:
        return [], 0, None, None
    stop = min(max(left), max(right))
    first = max(min(left), min(right), stop - days * DAY + freq if days is not None else 0)
    expected = max(0, (stop - first) // freq + 1)
    return [r for r in align(left, right) if first <= r[0] <= stop], expected, first, stop


def measured(rows: list[Aligned], method: Method, reason: str | None) -> Coefficient:
    if reason:
        return Coefficient(None, 0, reason)
    return coefficient([r[1] for r in rows], [r[2] for r in rows], method, minimum=MINIMUM)


def thin[T](values: list[T], limit: int = 600) -> list[T]:
    if len(values) <= limit:
        return values
    return values[: -1 : math.ceil((len(values) - 1) / (limit - 1))] + values[-1:]


def normalized_equity(
    rows: list[Aligned],
    left: dict[int, ReturnBar],
    right: dict[int, ReturnBar],
) -> list[dict[str, float]]:
    values = [
        (ts, left[ts].equity, right[ts].equity) for ts, _, _ in rows if ts in left and ts in right
    ]
    if not values or min(values[0][1:]) <= 0:
        return []
    _, a, b = values[0]
    return thin([{"ts": ts, "left": 100 * x / a, "right": 100 * y / b} for ts, x, y in values])


def overlap(
    left: Sample,
    right: Sample,
    marks_a: dict[int, ReturnBar],
    marks_b: dict[int, ReturnBar],
    rows: list[Aligned],
    freq: int,
) -> dict[str, Any]:
    if not rows or left.costs is None or right.costs is None:
        return {"available": False, "reason": "unsupported_or_no_overlap"}
    matched = {row[0] for row in rows}
    first, last = rows[0][0] - freq, rows[-1][0]
    pairs = [
        (marks_a[t], marks_b[t])
        for t in sorted(marks_a.keys() & marks_b.keys())
        if first < t <= last
        and ((t + freq - 1) // freq) * freq in matched
        and marks_a[t].notional is not None
        and marks_b[t].notional is not None
    ]
    if not pairs:
        return {"available": False, "reason": "unsupported_exposure"}
    notional_a = [a.notional or 0 for a, _ in pairs]
    notional_b = [b.notional or 0 for _, b in pairs]
    a, b = pairs[-1]
    own_a, own_b = notional_a[-1], notional_b[-1]
    instruments = [left.metadata["instrument"], right.metadata["instrument"]]
    exposures: dict[str, float] = {}
    total = abs(own_a) + abs(own_b)
    for symbol, value in zip(instruments, (own_a, own_b), strict=True):
        exposures[symbol] = exposures.get(symbol, 0) + (abs(value) / total if total else 0)
    return {
        "available": True,
        "observations": len(pairs),
        "as_of": a.ts,
        "shared_instruments": instruments[:1] if len(set(instruments)) == 1 else [],
        "signed_notional": [own_a, own_b],
        "notional_to_equity": [
            own_a / a.equity if a.equity > 0 else None,
            own_b / b.equity if b.equity > 0 else None,
        ],
        "direction": [
            "long" if value > 0 else "short" if value < 0 else "flat" for value in (own_a, own_b)
        ],
        "exposed_seconds": [
            sum(v != 0 for v in values) * BASE for values in (notional_a, notional_b)
        ],
        "simultaneous_seconds": sum(
            x != 0 and y != 0 for x, y in zip(notional_a, notional_b, strict=True)
        )
        * BASE,
        "same_direction_observations": sum(
            x * y > 0 for x, y in zip(notional_a, notional_b, strict=True)
        ),
        "simultaneous_losses": sum(left_r < 0 and right_r < 0 for _, left_r, right_r in rows),
        "underlying_gross_share": exposures,
    }


def prepare(
    samples: dict[str, Sample],
    freq: int,
) -> dict[str, dict[int, float]]:
    try:
        return {key: aggregate(sample.bars, freq) for key, sample in samples.items()}
    except ValueError as exc:
        raise DeskError(422, "invalid_return_observations") from exc


def pair_result(body: Analysis, samples: dict[str, Sample]) -> dict[str, Any]:
    left_key, right_key = body.ids
    left, right = samples[left_key], samples[right_key]
    freq = FREQUENCIES[body.frequency]
    aggregated = prepare(samples, freq)
    reason = compatibility(left, right, body.mode)
    rows, expected, _, _ = window_rows(aggregated[left_key], aggregated[right_key], freq, body.days)
    if reason:
        rows, expected = [], 0
    a, b = ({row.ts: row for row in s.bars} for s in (left, right))
    pearson = measured(rows, "pearson", reason)
    rho = pearson.value
    return {
        "simulated": True,
        "mode": body.mode,
        "frequency": body.frequency,
        "strategies": [left.metadata, right.metadata],
        "pearson": asdict(pearson),
        "effective_bets": effective_bets(np.array([[1.0, rho], [rho, 1.0]]))
        if rho is not None
        else None,
        "spearman": asdict(measured(rows, "spearman", reason)),
        "count": len(rows),
        "required": MINIMUM,
        "expected": expected,
        "coverage": len(rows) / expected if expected else None,
        "start": rows[0][0] - freq if rows else None,
        "end": rows[-1][0] if rows else None,
        "normalized_equity": normalized_equity(rows, a, b),
        "rolling": thin(rolling(rows, body.method, body.rolling_window, freq)),
        "rolling_window": body.rolling_window,
        "exposure": overlap(left, right, a, b, rows, freq),
        "aligned_returns": rows if body.include_returns else [],
        "funding": "excluded" if body.mode != "asset" else None,
    }


def common_window_bets(
    body: Analysis, aggregated: dict[str, dict[int, float]], compatible: bool
) -> tuple[int, float | None]:
    """Count common periods and measure effective bets from their Pearson matrix."""
    shared = sorted(set.intersection(*(set(aggregated[key]) for key in body.ids)))
    if shared and body.days is not None:
        first = shared[-1] - body.days * DAY + FREQUENCIES[body.frequency]
        shared = [ts for ts in shared if ts >= first]
    if not compatible or len(shared) < MINIMUM:
        return len(shared), None
    values = [[aggregated[key][ts] for ts in shared] for key in body.ids]
    if any(coefficient(row, row, "pearson", minimum=MINIMUM).value is None for row in values):
        return len(shared), None
    return len(shared), effective_bets(np.asarray(np.corrcoef(values)))


def matrix_result(body: Analysis, samples: dict[str, Sample]) -> dict[str, Any]:
    freq = FREQUENCIES[body.frequency]
    aggregated = prepare(samples, freq)
    size = len(body.ids)
    matrix: list[list[dict[str, Any]]] = [[{} for _ in range(size)] for _ in range(size)]
    compatible = True
    for i, j in combinations_with_replacement(range(size), 2):
        left, right = body.ids[i], body.ids[j]
        reason = compatibility(samples[left], samples[right], body.mode)
        compatible = compatible and reason is None
        rows, expected, _, _ = window_rows(aggregated[left], aggregated[right], freq, body.days)
        cell = {
            **asdict(measured(rows, body.method, reason)),
            "expected": expected if not reason else 0,
            "start": rows[0][0] - freq if rows and not reason else None,
            "end": rows[-1][0] if rows and not reason else None,
        }
        matrix[i][j] = matrix[j][i] = cell
    common_observations, bets = common_window_bets(body, aggregated, compatible)
    return {
        "simulated": True,
        "mode": body.mode,
        "method": body.method,
        "frequency": body.frequency,
        "sample_policy": "pairwise_complete",
        "common_observations": common_observations,
        "effective_bets": bets,
        "required": MINIMUM,
        "strategies": [samples[key].metadata for key in body.ids],
        "matrix": matrix,
    }


def intelligence_router(paper: PaperDesk) -> APIRouter:
    routes = APIRouter(prefix="/intelligence", tags=["Observed-market strategy intelligence"])

    @routes.get("/eligible")
    def eligible(mode: Mode = "backtest") -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        if mode == "backtest" and paper.market.path.is_file():
            with closing(paper.market.connect(read_only=True)) as db:
                for (body,) in db.execute("SELECT body FROM backtests ORDER BY rowid DESC"):
                    run = json.loads(gzip.decompress(body))
                    if run["strategy"]["source_type"] == "custom" and not paper.owns_custom(
                        run["strategy_id"],
                        run["strategy_version"],
                    ):
                        continue
                    items.append(historical_metadata(run))
        elif mode in ("paper", "live"):
            with paper.store.open() as db:
                for row in instance_rows(db):
                    expected = LIVE_MODE if mode == "live" else REPLAY_MODE
                    if (row["execution_mode"] or REPLAY_MODE) != expected:
                        continue
                    session = db.execute(
                        "SELECT * FROM paper_sessions WHERE id=?",
                        (row["session_id"],),
                    ).fetchone()
                    count = db.execute(
                        "SELECT COUNT(*) FROM paper_marks WHERE instance_id=?",
                        (row["id"],),
                    ).fetchone()[0]
                    items.append(paper_metadata(row, session, count))
        elif mode == "asset":
            items = [
                {
                    "id": d["id"],
                    "name": symbol,
                    "instrument": symbol,
                    "source": "OBSERVED ASSET",
                    "start": d["request"]["start"],
                    "end": d["finalized_end"],
                    "available": d["observations"] - 1,
                }
                for symbol in ("BTCUSD", "ETHUSD")
                for d in paper.market.datasets(symbol, "5m")
                if backtestable(d)
            ]
        return {"simulated": True, "mode": mode, "items": items}

    @routes.post("/pair")
    def pair(body: Analysis) -> dict[str, Any]:
        if len(body.ids) != 2:
            raise DeskError(422, "comparison_requires_two")
        return pair_result(body, read_samples(paper, body.mode, body.ids))

    @routes.post("/matrix")
    def matrix(body: Analysis) -> dict[str, Any]:
        if len(set(body.ids)) != len(body.ids):
            raise DeskError(422, "comparison_duplicate_selection")
        return matrix_result(body, read_samples(paper, body.mode, body.ids))

    return routes
