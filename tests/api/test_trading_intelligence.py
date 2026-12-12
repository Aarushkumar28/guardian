"""Mixed-product end-to-end acceptance on aligned deterministic candles."""

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_historical_paper import START, STEP, Tape, post

from guardian_api.catalog import Catalog
from guardian_api.main import create_app
from guardian_api.market_data import HistoryWindow, MarketStore, ingest
from guardian_api.settings import Settings

SIZE = 432


def test_portfolio_bets_use_observations_shared_by_every_strategy() -> None:
    from guardian_api.intelligence import Analysis, Sample, matrix_result
    from guardian_risk.return_comparison import ReturnBar

    def sample(key: str, start: int, end: int) -> Sample:
        return Sample(
            {"id": key, "instrument": "BTCUSD", "dataset_id": "shared"},
            [ReturnBar(START + STEP * i, i / 1000, 100.0) for i in range(start, end)],
            None,
        )

    samples = {"a": sample("a", 0, 70), "b": sample("b", 20, 90), "c": sample("c", 45, 95)}
    body = Analysis(mode="backtest", ids=list(samples), frequency="5m", days=None)
    result = matrix_result(body, samples)
    assert result["common_observations"] == 24
    assert result["effective_bets"] is None
    assert result["matrix"][0][1]["value"] == pytest.approx(1)
    samples["c"] = sample("c", 39, 95)
    result = matrix_result(body, samples)
    assert result["common_observations"] == 30
    assert result["effective_bets"] == pytest.approx(1)


class WaveTape(Tape):
    def page(self, symbol: str, resolution: str, start: int, stop: int) -> list[object]:
        values = []
        for i in range(SIZE):
            ts = START + STEP * i
            p = 110 + 20 * math.sin(i / (8 if symbol == "BTCUSD" else 11)) + i / 200
            if start <= ts < stop:
                values.append({"time": ts, "open": p, "high": p, "low": p, "close": p})
        return values


def test_custom_versions_backtest_mixed_portfolio_and_comparison(tmp_path: Path) -> None:
    market = MarketStore(tmp_path / "market.db")
    end = START + SIZE * STEP
    ids = {
        s: ingest(
            WaveTape(),
            market,
            HistoryWindow(s, "5m", START, end),
            now=datetime.fromtimestamp(end, UTC),
        ).id
        for s in ("BTCUSD", "ETHUSD")
    }
    settings = Settings(
        _env_file=None, GUARDIAN_DB_PATH=tmp_path / "desk.db", GUARDIAN_MARKET_DB_PATH=market.path
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        choices = client.get("/trading-bot/templates").json()["templates"]
        invalid = {**choices["ema"], "entry": {"left": "missing", "right": 1, "operator": "above"}}
        assert not post(client, "/trading-bot/validate", invalid)["valid"]
        ids_custom: list[str] = []
        runs: list[str] = []
        for key, symbol in (("momentum", "BTCUSD"), ("rsi", "ETHUSD")):
            cfg = {**choices[key], "instrument": symbol}
            assert post(client, "/trading-bot/validate", cfg)["valid"]
            bot = post(client, "/trading-bot", cfg)["strategy_id"]
            ids_custom.append(bot)
            version = post(client, f"/trading-bot/{bot}/versions", {})["definition"]
            assert version["strategy_version"] == "1"
            run = post(
                client, f"/trading-bot/{bot}/versions/1/backtests", {"dataset_id": ids[symbol]}
            )
            assert run["metrics"]["ending_equity"] > 0
            runs.append(run["run_id"])
        for strategy, symbol in (("alpha-trend-btc", "BTCUSD"), ("alpha-trend-eth", "ETHUSD")):
            run = post(client, f"/marketplace/{strategy}/backtests", {"dataset_id": ids[symbol]})
            runs.append(run["run_id"])

        def pair(mode: str, left: str, right: str, **kwargs: Any) -> Any:
            return post(
                client,
                "/intelligence/pair",
                {
                    "mode": mode,
                    "ids": [left, right],
                    "frequency": "5m",
                    "days": None,
                    **kwargs,
                },
            )

        matrix = post(
            client, "/intelligence/matrix", {"mode": "backtest", "ids": runs, "frequency": "5m"}
        )
        assert [s["source"] for s in matrix["strategies"]] == [
            "CUSTOM",
            "CUSTOM",
            "MARKETPLACE",
            "MARKETPLACE",
        ]
        for i, j in ((0, 1), (0, 2), (2, 3)):
            result = pair("backtest", runs[i], runs[j], include_returns=True)
            assert result["count"] == SIZE - 1
            assert result["normalized_equity"][0]["left"] == 100
            assert result["pearson"]["value"] == matrix["matrix"][i][j]["value"]
            assert matrix["matrix"][i][j] == matrix["matrix"][j][i]
        asset = pair("asset", ids["BTCUSD"], ids["ETHUSD"])
        assert asset["count"] == SIZE - 1 and not asset["exposure"]["available"]

        session = post(
            client, "/historical-paper/sessions", {"datasets": ids, "start": START, "end": end}
        )
        market_sub = post(
            client,
            "/historical-paper/subscriptions",
            {
                "strategy_id": "alpha-trend-btc",
                "allocated_capital": 10000,
                "request_id": "market",
            },
        )["id"]
        post(client, f"/historical-paper/subscriptions/{market_sub}/control", {"action": "start"})
        custom_sub = post(
            client,
            f"/trading-bot/{ids_custom[0]}/versions/1/activate",
            {
                "allocated_capital": 10000,
                "session_id": session["id"],
                "request_id": "custom",
            },
        )["id"]
        assert pair("paper", market_sub, custom_sub)["pearson"]["reason"] == "insufficient"
        draft = {**choices["momentum"], "name": "Updated while running"}
        assert client.put(f"/trading-bot/{ids_custom[0]}", json=draft).status_code == 200
        assert (
            post(client, f"/trading-bot/{ids_custom[0]}/versions", {})["definition"][
                "strategy_version"
            ]
            == "2"
        )

        def advance(cursor: int, count: int) -> None:
            post(
                client,
                "/historical-paper/session/control",
                {
                    "action": "step",
                    "session_id": session["id"],
                    "cursor": cursor,
                    "count": count,
                },
            )

        advance(START, 300)
        post(client, f"/historical-paper/subscriptions/{custom_sub}/control", {"action": "pause"})
        advance(START + 300 * STEP, 10)
        post(client, f"/historical-paper/subscriptions/{custom_sub}/control", {"action": "resume"})
        advance(START + 310 * STEP, 10)
        result = pair("paper", market_sub, custom_sub)
        # Pausing suppresses signals, while open positions continue to be marked.
        assert result["count"] == 319 and result["pearson"]["value"] is not None
        assert result["exposure"]["observations"] == 319
        snapshot = client.get("/historical-paper/account").json()
        assert snapshot["reconciliation_error"] == pytest.approx(0, abs=1e-8)
        view = client.get(f"/historical-paper/subscriptions/{custom_sub}").json()
        assert view["fills"] and view["instance"]["strategy_version"] == "1"
        assert view["instance"]["name"] == choices["momentum"]["name"]
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as reopened:
        assert reopened.get("/historical-paper/account").json() == snapshot
        assert reopened.get(f"/historical-paper/subscriptions/{custom_sub}").json() == view
        assert len(reopened.get("/trading-bot").json()["items"]) == 2

    isolated = settings.model_copy(
        update={
            "historical_paper_db_path": tmp_path / "isolated-paper.db",
            "db_path": tmp_path / "isolated-stress.db",
        }
    )
    with TestClient(create_app(isolated, catalog=Catalog(k=20))) as other:
        visible = other.get("/intelligence/eligible").json()["items"]
        assert {item["id"] for item in visible} == set(runs[2:])
        assert other.get(f"/backtests/{runs[0]}").status_code == 404
        assert (
            other.post(
                "/intelligence/pair",
                json={
                    "mode": "backtest",
                    "ids": [runs[0], runs[2]],
                },
            ).status_code
            == 404
        )
