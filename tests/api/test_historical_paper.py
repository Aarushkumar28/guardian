"""Paper replay uses one market clock, with transactional and causal accounting."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from guardian_api.catalog import Catalog
from guardian_api.main import create_app
from guardian_api.market_data import HistoryWindow, MarketStore, ingest
from guardian_api.settings import Settings

START = 1781395200
STEP = 300
PRICES = [5, 4, 3, 6, 8, 9, 1, 2, 4, 5]
END = START + len(PRICES) * STEP


class Tape:
    page_size = 2000
    source_endpoint = "fixture"

    def product(self, symbol: str) -> object:
        return {
            "id": 27 if symbol == "BTCUSD" else 3136,
            "symbol": symbol,
            "contract_type": "perpetual_futures",
            "notional_type": "vanilla",
            "contract_unit_currency": symbol[:3],
            "contract_value": 1,
            "tick_size": 0.01,
            "quoting_asset": {"symbol": "USD"},
            "settling_asset": {"symbol": "USD"},
        }

    def page(self, symbol: str, resolution: str, start: int, stop: int) -> list[object]:
        prices = [p * (1 if symbol == "BTCUSD" else 2) for p in PRICES]
        return [
            {"time": START + i * STEP, "open": p, "high": p, "low": p, "close": p}
            for i, p in enumerate(prices)
            if start <= START + i * STEP < stop
        ]


def fixture(tmp_path: Path) -> tuple[Settings, dict[str, str]]:
    market = MarketStore(tmp_path / "market.db")
    ids = {
        s: ingest(
            Tape(), market, HistoryWindow(s, "5m", START, END), now=datetime.fromtimestamp(END, UTC)
        ).id
        for s in ("BTCUSD", "ETHUSD")
    }
    settings = Settings(
        _env_file=None, GUARDIAN_DB_PATH=tmp_path / "desk.db", GUARDIAN_MARKET_DB_PATH=market.path
    )
    return settings, ids


def post(client: TestClient, path: str, body: dict[str, Any]) -> Any:
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def subscribe(client: TestClient, name: str, capital: int, key: str) -> Any:
    return post(
        client,
        "/historical-paper/subscriptions",
        {
            "strategy_id": name,
            "allocated_capital": capital,
            "config": {"fast": 2, "slow": 3},
            "request_id": key,
        },
    )


def test_allocations_shared_clock_pause_stop_and_recovery(tmp_path: Path) -> None:
    settings, ids = fixture(tmp_path)
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        assert len(client.get("/marketplace").json()["items"]) == 7
        account = client.get("/historical-paper/account").json()
        assert account["equity"] == account["unallocated"] == 50_000
        btc = subscribe(client, "alpha-trend-btc", 10_000, "alpha-btc")
        eth = subscribe(client, "alpha-trend-eth", 10_000, "alpha-eth")
        momentum = post(
            client,
            "/historical-paper/subscriptions",
            {
                "strategy_id": "btc-momentum",
                "allocated_capital": 5000,
                "config": {"lookback": 2},
                "request_id": "momentum",
            },
        )
        assert client.get("/historical-paper/account").json()["unallocated"] == 25000
        again = subscribe(client, "alpha-trend-btc", 10_000, "alpha-btc")
        assert again["id"] == btc["id"]
        assert (
            client.post(
                "/historical-paper/subscriptions",
                json={
                    "strategy_id": "alpha-trend-btc",
                    "allocated_capital": 31_000,
                    "request_id": "too-much",
                },
            ).status_code
            == 409
        )
        session = post(
            client,
            "/historical-paper/sessions",
            {
                "datasets": ids,
                "start": START,
                "end": END,
            },
        )
        prefix = "/historical-paper/subscriptions/"
        for item in (btc, eth, momentum):
            post(client, prefix + item["id"] + "/control", {"action": "start"})
        step = "/historical-paper/session/control"

        def advance(cursor: int, count: int = 1) -> Any:
            return post(
                client,
                step,
                {"action": "step", "session_id": session["id"], "cursor": cursor, "count": count},
            )

        assert advance(START, 5)["cursor"] == START + 5 * STEP
        detail = prefix + btc["id"]
        assert client.get(detail).json()["instance"]["latest"]["contracts"] > 0
        post(client, detail + "/control", {"action": "pause"})
        advance(START + 5 * STEP)
        paused = client.get(detail).json()
        assert paused["instance"]["status"] == "paused"
        assert paused["equity"][-1]["equity"] > paused["equity"][-2]["equity"]
        assert paused["instance"]["last_evaluated"] == START + 5 * STEP
        assert (
            client.post(
                step,
                json={"action": "step", "session_id": session["id"], "cursor": START + 5 * STEP},
            ).status_code
            == 409
        )
        post(client, detail + "/control", {"action": "resume"})
        post(client, detail + "/control", {"action": "stop", "policy": "retain"})
        advance(START + 6 * STEP)
        assert client.get(detail).json()["instance"]["latest"]["contracts"] > 0
        post(client, detail + "/control", {"action": "stop", "policy": "close"})
        advance(START + 7 * STEP)
        result = client.get(detail).json()
        assert result["instance"]["released"]
        assert len(result["fills"]) == 2
        assert result["fills"][0]["ts"] == START + 4 * STEP
        assert result["equity"][-1]["periodic_return"] is not None
        older = client.get("/historical-paper/account").json()
        assert older["equity"] == pytest.approx(
            50_000 + older["realized_pnl"] + older["unrealized_pnl"] - older["fees"]
        )
        assert older["allocated_capital"] == 15_000
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as rebuilt:
        assert rebuilt.get(detail).json() == result
        assert rebuilt.get("/historical-paper/account").json() == older
        assert rebuilt.get("/historical-paper/session").json()["status"] == "paused"


def test_sequential_and_batch_match_with_speed_and_restart(tmp_path: Path) -> None:
    settings, ids = fixture(tmp_path)
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        item = subscribe(client, "alpha-trend-btc", 10_000, "only")
        bench = post(
            client,
            "/marketplace/alpha-trend-btc/backtests",
            {
                "dataset_id": ids["BTCUSD"],
                "config": {"fast": 2, "slow": 3},
            },
        )
        session = post(
            client,
            "/historical-paper/sessions",
            {
                "datasets": ids,
                "start": START,
                "end": END,
            },
        )
        path = f"/historical-paper/subscriptions/{item['id']}"
        post(client, path + "/control", {"action": "start"})
        step = "/historical-paper/session/control"
        post(client, step, {"action": "speed", "session_id": session["id"], "speed": 30})
        post(
            client,
            step,
            {"action": "step", "session_id": session["id"], "cursor": START, "count": 5},
        )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        post(client, step, {"action": "speed", "session_id": session["id"], "speed": 1})
        post(
            client,
            step,
            {"action": "step", "session_id": session["id"], "cursor": START + 5 * STEP, "count": 5},
        )
        history = client.get(path).json()
        marks = client.get(f"/backtests/{bench['run_id']}/equity").json()["items"]
        midpoint = [(row["equity"], row["periodic_return"]) for row in marks]
        assert [(row["equity"], row["periodic_return"]) for row in history["equity"]] == midpoint
        assert len({f["order_id"] for f in history["fills"]}) == len(history["fills"])


def test_missing_bar_rolls_back_whole_batch(tmp_path: Path) -> None:
    from contextlib import closing

    settings, ids = fixture(tmp_path)
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        item = subscribe(client, "alpha-trend-btc", 1000, "gap-check")
        session = post(
            client, "/historical-paper/sessions", {"datasets": ids, "start": START, "end": END}
        )
        path = f"/historical-paper/subscriptions/{item['id']}"
        post(client, path + "/control", {"action": "start"})
        with closing(MarketStore(settings.market_db_path).connect()) as db, db:
            db.execute("DELETE FROM candles WHERE symbol='ETHUSD' AND ts=?", (START + 3 * STEP,))
        response = client.post(
            "/historical-paper/session/control",
            json={
                "action": "step",
                "session_id": session["id"],
                "cursor": START,
                "count": 5,
            },
        )
        assert response.status_code == 409
        assert response.json()["code"] == "paper_market_gap"
        assert client.get("/historical-paper/session").json()["cursor"] == START
        history = client.get(path).json()
        assert history["equity"] == [] and history["orders"] == [] and history["fills"] == []
        assert client.post(path + "/control", json={"action": "start"}).status_code == 409


def test_worker_advances_and_recovers_paused(tmp_path: Path) -> None:
    from time import monotonic, sleep

    settings, ids = fixture(tmp_path)
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        sub = subscribe(client, "alpha-trend-eth", 1000, "worker")
        session = post(
            client,
            "/historical-paper/sessions",
            {
                "datasets": ids,
                "start": START,
                "end": END,
            },
        )
        path = "/historical-paper/session/control"
        post(client, f"/historical-paper/subscriptions/{sub['id']}/control", {"action": "start"})
        post(client, path, {"action": "play", "session_id": session["id"]})
        deadline = monotonic() + 3
        while monotonic() < deadline:
            if client.get("/historical-paper/session").json()["cursor"] > START:
                break
            sleep(0.05)
        else:
            pytest.fail("historical execution worker did not advance")
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as rebuilt:
        assert rebuilt.get("/historical-paper/session").json()["status"] == "paused"
        series = rebuilt.get(f"/historical-paper/subscriptions/{sub['id']}").json()
        assert series["instance"]["last_evaluated"] is not None
        assert len(series["equity"]) >= 1
