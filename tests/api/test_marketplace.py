"""Exercise actual ingest → catalog → API → accounting without external connectivity."""

from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from guardian_api.catalog import Catalog
from guardian_api.main import create_app
from guardian_api.market_data import HistoryWindow, MarketStore, ingest
from guardian_api.settings import Settings
from guardian_delta.history import DeltaHistory

START = 1_780_000_200
END = START + 7 * 300


def load_fixture(path: Path, *, gap: bool = False) -> str:
    def reply(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/products/BTCUSD":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": {
                        "id": 27,
                        "symbol": "BTCUSD",
                        "contract_type": "perpetual_futures",
                        "notional_type": "vanilla",
                        "contract_value": "1",
                        "contract_unit_currency": "BTC",
                        "tick_size": "0.01",
                        "quoting_asset": {"symbol": "USD"},
                        "settling_asset": {"symbol": "USD"},
                    },
                },
            )
        bars = [
            {"time": START + i * 300, "open": p, "high": p, "low": p, "close": p}
            for i, p in enumerate([5, 4, 3, 6, 8, 1, 2])
            if not gap or i != 3
        ]
        return httpx.Response(200, json={"success": True, "result": bars})

    transport = httpx.MockTransport(reply)
    with httpx.Client(base_url="https://test.invalid", transport=transport) as http:
        return ingest(
            DeltaHistory(http),
            MarketStore(path),
            HistoryWindow("BTCUSD", "5m", START, END),
            now=datetime.fromtimestamp(END, UTC),
        ).id


def test_marketplace_runs_returns_and_persists(tmp_path: Path) -> None:
    market = tmp_path / "market.db"
    dataset = load_fixture(market)
    settings = Settings(
        _env_file=None,
        GUARDIAN_DB_PATH=tmp_path / "desk.db",
        GUARDIAN_MARKET_DB_PATH=market,
    )
    path = "/marketplace/alpha-trend-btc"
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        assert client.get("/marketplace").json()["items"][0]["name"] == "AlphaTrend BTC"
        listing = client.get(path).json()
        assert listing["datasets"][0]["id"] == dataset
        assert listing["datasets"][0]["simulated"] is False
        assert client.get(f"/marketplace/datasets/{dataset}").json()["dataset"]["observations"] == 7
        assert (
            client.post(
                f"{path}/backtests",
                json={
                    "dataset_id": dataset,
                    "config": {"fast": 3, "slow": 2},
                },
            ).status_code
            == 422
        )
        body = {
            "dataset_id": dataset,
            "config": {
                "fast": 2,
                "slow": 3,
                "initial_capital": 1000,
                "fee_bps": 10,
                "slippage_bps": 100,
            },
        }
        replay_before = client.get("/replay").json()
        response = client.post(f"{path}/backtests", json=body)
        assert response.status_code == 200, response.text
        run = response.json()
        assert run["funding"] == "excluded"
        assert run["metrics"]["ending_equity"] == 816.6982
        assert client.post(f"{path}/backtests", json=body).json() == run
        assert client.get("/orders").json()["items"] == []
        assert client.get("/replay").json() == replay_before
        run_id = run["run_id"]
        series = client.get(f"/backtests/{run_id}/equity").json()
        assert len(series["items"]) == 7
        assert series["initial_capital"] == 1000
        assert series["return_frequency"] == "5m"
        assert series["items"][-1]["equity"] == run["metrics"]["ending_equity"]
        assert series["items"][0]["periodic_return"] is None
        assert series["items"][-1]["strategy_id"] == "alpha-trend-btc"
        fills = client.get(f"/backtests/{run_id}/trades").json()
        assert fills["items"][0]["net_pnl"] < 0
        assert fills["fills"][0]["ts"] > fills["fills"][0]["decision_bar_ts"]
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        assert client.get(f"/backtests/{run_id}").json() == run


def test_marketplace_rejects_incomplete_and_handles_empty_catalog(tmp_path: Path) -> None:
    market = tmp_path / "market.db"
    settings = Settings(
        _env_file=None,
        GUARDIAN_DB_PATH=tmp_path / "desk.db",
        GUARDIAN_MARKET_DB_PATH=market,
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        assert not client.get("/marketplace/alpha-trend-btc").json()["datasets"]
        assert not market.exists()
        dataset = load_fixture(market, gap=True)
        response = client.post(
            "/marketplace/alpha-trend-btc/backtests", json={"dataset_id": dataset}
        )
        assert response.status_code == 422
        assert response.json()["code"] == "incomplete_dataset"


def test_catalogue_sparkline_uses_persisted_equity(tmp_path: Path) -> None:
    market = tmp_path / "market.db"
    dataset = load_fixture(market)
    settings = Settings(
        _env_file=None, GUARDIAN_DB_PATH=tmp_path / "desk.db", GUARDIAN_MARKET_DB_PATH=market
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        run = client.post(
            "/marketplace/alpha-trend-btc/backtests",
            json={"dataset_id": dataset, "config": {"fast": 2, "slow": 3}},
        ).json()
        result = client.get("/marketplace").json()["items"][0]["backtest"]
        assert result["dataset_id"] == dataset
        assert result["sparkline"][-1] == {
            "ts": run["end"],
            "equity": run["metrics"]["ending_equity"],
        }
        assert result["total_return"] == run["metrics"]["total_return"]
