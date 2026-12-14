"""Run the Phase 3 acceptance workflow on locally imported observed market data."""

from __future__ import annotations

import argparse
import json
import math
import tempfile
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx import Response

from guardian_api.catalog import Catalog
from guardian_api.main import create_app
from guardian_api.settings import Settings


def checked(response: Response) -> dict[str, Any]:
    response.raise_for_status()
    value: dict[str, Any] = response.json()
    return value


def exercise(client: TestClient) -> dict[str, Any]:
    def get(path: str) -> dict[str, Any]:
        return checked(client.get(path))

    def post(path: str, data: dict[str, Any]) -> dict[str, Any]:
        return checked(client.post(path, json=data))

    market = "/marketplace"
    paper = "/historical-paper"
    templates = get("/trading-bot/templates")["templates"]
    catalogue = get(market)["items"]
    assert len(catalogue) == 4
    options = get(f"{paper}/datasets")["items"]
    for symbol in ("BTCUSD", "ETHUSD"):
        if not options.get(symbol):
            raise RuntimeError(f"Import complete local five-minute candles for {symbol} first.")
    datasets = {
        symbol: max(items, key=lambda item: item["observations"])
        for symbol, items in options.items()
    }
    keys = {symbol: item["id"] for symbol, item in datasets.items()}
    start = max(item["request"]["start"] for item in datasets.values())
    end = min(item["finalized_end"] for item in datasets.values())
    if end - start < 7 * 86400:
        raise RuntimeError("This demonstration requires at least seven aligned historical days.")
    runs: dict[str, Any] = {}
    ids: dict[str, str] = {}
    custom: dict[str, str] = {}
    for name, symbol in (("alpha-trend-btc", "BTCUSD"), ("alpha-trend-eth", "ETHUSD")):
        assert get(f"{market}/{name}")["strategy"]["source_type"] == "MARKETPLACE"
        runs[name] = post(
            f"{market}/{name}/backtests",
            {
                "dataset_id": keys[symbol],
                "start": start,
                "end": end,
            },
        )
        ids[name] = post(
            f"{paper}/subscriptions",
            {
                "strategy_id": name,
                "allocated_capital": 10_000,
                "request_id": name,
            },
        )["id"]
    for name, template, symbol in (
        ("My BTC Momentum Bot", "momentum", "BTCUSD"),
        ("My ETH RSI Bot", "rsi", "ETHUSD"),
    ):
        config = {**templates[template], "name": name, "instrument": symbol}
        assert post("/trading-bot/validate", config)["valid"]
        key = post("/trading-bot", config)["strategy_id"]
        custom[name] = key
        version = post(f"/trading-bot/{key}/versions", {})["definition"]["strategy_version"]
        runs[name] = post(
            f"/trading-bot/{key}/versions/{version}/backtests",
            {
                "dataset_id": keys[symbol],
                "start": start,
                "end": end,
            },
        )
    comparison = {"frequency": "1h", "days": None, "method": "pearson", "rolling_window": 24}
    historical = post(
        "/intelligence/matrix",
        {
            **comparison,
            "mode": "backtest",
            "ids": [value["run_id"] for value in runs.values()],
        },
    )
    pair = post(
        "/intelligence/pair",
        {
            **comparison,
            "mode": "backtest",
            "ids": [
                runs["alpha-trend-btc"]["run_id"],
                runs["My BTC Momentum Bot"]["run_id"],
            ],
        },
    )
    assert pair["pearson"]["value"] is not None and pair["spearman"]["value"] is not None
    assets = post("/intelligence/pair", {**comparison, "mode": "asset", "ids": list(keys.values())})
    session = post(
        f"{paper}/sessions", {"datasets": keys, "start": start, "end": start + 7 * 86400}
    )
    for key in ids.values():
        post(f"{paper}/subscriptions/{key}/control", {"action": "start"})
    for name, key in custom.items():
        ids[name] = post(
            f"/trading-bot/{key}/versions/1/activate",
            {
                "allocated_capital": 10_000,
                "request_id": key,
                "session_id": session["id"],
            },
        )["id"]
    before = post(
        "/intelligence/pair", {**comparison, "mode": "paper", "ids": list(ids.values())[:2]}
    )
    assert before["pearson"]["reason"] == "insufficient"
    paused = post(
        f"{paper}/session/control",
        {
            "action": "step",
            "session_id": session["id"],
            "cursor": start,
            "count": 864,
        },
    )
    details = {name: get(f"{paper}/subscriptions/{key}") for name, key in ids.items()}
    account = get(f"{paper}/account")
    assert abs(account["reconciliation_error"]) < 1e-7
    assert math.isclose(
        account["equity"],
        account["initial_capital"]
        + account["realized_pnl"]
        + account["unrealized_pnl"]
        - account["fees"],
        abs_tol=1e-7,
    )
    actual = post(
        "/intelligence/pair",
        {
            **comparison,
            "mode": "paper",
            "ids": [
                ids["alpha-trend-btc"],
                ids["My BTC Momentum Bot"],
            ],
        },
    )
    assert actual["pearson"]["value"] is not None
    for detail in details.values():
        assert len({f["order_id"] for f in detail["fills"]}) == len(detail["fills"])
    return {
        "dataset_ids": keys,
        "runs": runs,
        "matrix": historical,
        "historical": pair,
        "assets": assets,
        "session": paused,
        "paper": actual,
        "account": account,
        "custom": custom,
        "paper_strategies": {
            name: {
                "id": ids[name],
                "last": detail["instance"]["latest"],
                "signals": len(detail["signals"]),
                "fills": len(detail["fills"]),
                "returns": detail["return_observation_count"],
            }
            for name, detail in details.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--market", type=Path, default=Path("data/market.db"))
    parser.add_argument("--parent", type=Path, default=Path(tempfile.gettempdir()))
    args = parser.parse_args()
    work = Path(tempfile.mkdtemp(prefix="guardian-phase3-demo-", dir=args.parent))
    settings = Settings(
        GUARDIAN_DB_PATH=work / "stress.db",
        GUARDIAN_MARKET_DB_PATH=args.market,
        GUARDIAN_HISTORICAL_PAPER_DB_PATH=work / "paper.db",
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        report = exercise(client)
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as reopened:
        assert checked(reopened.get("/historical-paper/session")) == report["session"]
        assert checked(reopened.get("/historical-paper/account")) == report["account"]
        assert len(checked(reopened.get("/trading-bot"))["items"]) == 2
        for item in report["paper_strategies"].values():
            details = checked(reopened.get(f"/historical-paper/subscriptions/{item['id']}"))
            assert len(details["fills"]) == item["fills"]
            assert details["instance"]["latest"] == item["last"]
            assert details["return_observation_count"] == item["returns"]
    print(json.dumps({"directory": str(work), **report}, indent=2))


if __name__ == "__main__":
    main()
