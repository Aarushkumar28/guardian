"""Recorded response shapes from Delta India, with synthetic test observations."""

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from guardian_api.market_data import (
    Candle,
    HistoryWindow,
    MarketStore,
    candle_time,
    ingest,
)
from guardian_delta.history import DeltaHistory

START = 1_780_000_200
STEP = 300


def candle(ts: int, **extra: float) -> dict[str, int | float]:
    return {"time": ts, "open": 100, "high": 102, "low": 99, "close": 101, "volume": 5, **extra}


def product() -> dict[str, object]:
    return {
        "id": 27,
        "symbol": "BTCUSD",
        "contract_type": "perpetual_futures",
        "notional_type": "vanilla",
        "contract_value": "0.001",
        "contract_unit_currency": "BTC",
        "tick_size": "0.5",
        "quoting_asset": {"symbol": "USD"},
        "settling_asset": {"symbol": "USD"},
    }


def test_timestamps_and_candle_validation() -> None:
    assert candle_time("2026-06-14T05:30:00+05:30") == candle_time("2026-06-14T00:00:00Z")
    with pytest.raises(ValueError, match="timezone"):
        candle_time("2026-06-14T00:00:00")
    with pytest.raises(ValueError, match="OHLC"):
        Candle.from_payload(candle(START, low=101))
    with pytest.raises(ValueError, match="volume"):
        Candle.from_payload(candle(START, volume=-1))
    with pytest.raises(ValueError, match="OHLC"):
        Candle.from_payload(candle(START, close=float("nan")))
    with pytest.raises(ValueError, match="aligned"):
        HistoryWindow("BTCUSD", "5m", START + 1, START + STEP)


def test_ingest_checks_pages_retries_duplicates_gaps_and_incomplete(tmp_path: Path) -> None:
    calls: list[tuple[int, int]] = []
    waits: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v2/products/"):
            return httpx.Response(200, json={"success": True, "result": product()})
        lo = int(request.url.params["start"])
        hi = int(request.url.params["end"])
        calls.append((lo, hi))
        if len(calls) == 1:
            return httpx.Response(429, headers={"X-RATE-LIMIT-RESET": "1500"})
        if lo == START:
            rows = [candle(START), candle(START), candle(START + STEP, high=99)]
        else:
            rows = [candle(START + 2 * STEP), candle(START + 3 * STEP)]
        return httpx.Response(200, json={"success": True, "result": rows})

    market = MarketStore(tmp_path / "market.db")
    now = datetime.fromtimestamp(START + 3 * STEP + 20, UTC)
    request = HistoryWindow("BTCUSD", "5m", START, START + 4 * STEP)
    with httpx.Client(
        base_url="https://test.invalid", transport=httpx.MockTransport(handler)
    ) as http:
        client = DeltaHistory(http, page_size=2, wait=waits.append)
        report = ingest(client, market, request, now=now)
        again = ingest(client, market, request, now=now)
    assert waits == [1.5]
    assert calls[:3] == [(START, START + 2 * STEP - 1)] * 2 + [
        (START + 2 * STEP, START + 3 * STEP - 1)
    ]
    assert report.expected == 3
    assert report.incomplete_excluded == 1
    assert report.observations == 2
    assert report.duplicates == 1
    assert report.validation_failures == 1
    assert report.missing == [(START + STEP, START + 2 * STEP)]
    assert again.id == report.id
    assert again.inserted == 0
    assert len(market.bars(request)) == 2


def test_incremental_fills_missing_without_retrieving_present_bars(tmp_path: Path) -> None:
    starts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v2/products/"):
            return httpx.Response(200, json={"success": True, "result": product()})
        lo, hi = (int(request.url.params[p]) for p in ("start", "end"))
        starts.append(lo)
        return httpx.Response(
            200, json={"success": True, "result": [candle(t) for t in range(lo, hi + 1, STEP)]}
        )

    market = MarketStore(tmp_path / "market.db")
    now = datetime.fromtimestamp(START + 10 * STEP, UTC)
    with httpx.Client(
        base_url="https://test.invalid", transport=httpx.MockTransport(handler)
    ) as http:
        client = DeltaHistory(http)
        ingest(client, market, HistoryWindow("BTCUSD", "5m", START, START + 2 * STEP), now=now)
        req = HistoryWindow("BTCUSD", "5m", START, START + 4 * STEP)
        report = ingest(client, market, req, now=now, incremental=True)
        same = ingest(client, market, req, now=now, incremental=True)
    assert starts == [START, START + 2 * STEP]
    assert report.observations == 4 and report.inserted == 2 and report.missing == []
    assert same.id == report.id and same.inserted == 0
    assert market.dataset(report.id) == report.dataset()
