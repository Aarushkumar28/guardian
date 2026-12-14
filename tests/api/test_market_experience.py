"""One chronological tape must drive charts, strategy decisions and the paper account."""

from math import isclose
from pathlib import Path

from guardian_api.experience import ExperienceDesk, Recording
from guardian_api.market_data import MarketStore
from guardian_api.paper_storage import STEP
from guardian_api.unified_paper import read_book


def test_clock_marks_fills_and_forming_candle(tmp_path: Path) -> None:
    desk = ExperienceDesk(MarketStore(tmp_path / "market.db"), tmp_path / "paper.db", Recording())
    desk.recover()
    first = desk.frame()
    assert len(first["assets"]) == 4
    key = first["session_id"]
    bot = desk.subscribe("btc-breakout", 10000, {"lookback": 2}, "test-id", session_id=key)
    assert bot["status"] == "running"
    desk.control_session("pause", key, None, 1, None)
    desk.tick(False)
    assert desk.frame()["as_of"] == first["as_of"]
    desk.control_session("speed", key, None, 1, 10)
    desk.control_session("play", key, None, 1, None)
    for _ in range(12):
        desk.tick(False)
    frame = desk.frame()
    assert frame["as_of"] == first["as_of"] + STEP * 120
    assert frame["activity"] and desk.detail(bot["id"])["fills"]
    with desk.store.open() as db:
        book = read_book(db, 0)
    for symbol, asset in frame["assets"].items():
        assert asset["candles"][-1]["close"] == asset["price"] == book.market.spot[symbol[:-3]]  # type: ignore[union-attr]
    desk.control_session("pause", key, None, 1, None)
    desk.recover()
    assert desk.frame()["state"] == "paused"
    assert desk.frame()["as_of"] == frame["as_of"]


def test_recording_continues_as_labelled_simulation_without_a_price_gap() -> None:
    tape = Recording()
    last, first = tape.at(tape.end - STEP), tape.at(tape.end)
    for symbol in last:
        assert last[symbol].close == first[symbol].open
        assert first[symbol].ts == tape.end


def test_review_and_reduction_are_atomic_and_retriable(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from guardian_api.catalog import Catalog
    from guardian_api.main import create_app
    from guardian_api.settings import Settings

    settings = Settings(
        _env_file=None,
        GUARDIAN_MARKET_EXPERIENCE=True,
        GUARDIAN_MARKET_DB_PATH=tmp_path / "market.db",
        GUARDIAN_DB_PATH=tmp_path / "desk.db",
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        pause = client.post("/experience/control", json={"action": "pause"}).json()
        fit = client.post(
            "/paper-portfolio/marketplace-fit",
            json={
                "strategy_id": "btc-breakout",
                "allocated_capital": 15000,
                "config": {"lookback": 2},
            },
        ).json()
        body = {
            "strategy_id": "btc-breakout",
            "capital": 15000,
            "config": {"lookback": 2},
            "snapshot_id": fit["snapshot_id"],
            "request_id": "experience-breakout",
        }
        assert (
            client.post("/experience/activate", json={**body, "snapshot_id": "stale"}).status_code
            == 409
        )
        item = client.post("/experience/activate", json=body).json()
        assert item["status"] == "running"
        assert client.post("/experience/activate", json=body).json()["id"] == item["id"]
        assert (
            client.post(
                "/historical-paper/session/control",
                json={"action": "step", "session_id": pause["id"], "cursor": pause["cursor"]},
            ).status_code
            == 409
        )
        paper = ExperienceDesk(
            MarketStore(settings.market_db_path), tmp_path / "historical-paper.db", Recording()
        )
        with paper.store.open(write=True) as db:
            row = db.execute("SELECT * FROM paper_sessions WHERE id=?", (pause["id"],)).fetchone()
            for _ in range(100):
                paper.advance(db, row, 1)
                row = db.execute(
                    "SELECT * FROM paper_sessions WHERE id=?", (pause["id"],)
                ).fetchone()
                account = read_book(db, 0).account
                if account["positions"] and account["positions"][0]["contracts"] > 1:
                    break
        overview = client.get("/experience/guardian").json()
        assert overview["events"] and overview["curve"] and overview["instances"]
        assert overview["account"]["positions"] == paper.account()["positions"]
        fit = client.post(
            "/experience/fit",
            json={
                "strategy_id": "alpha-trend-eth",
                "capital": 10000,
            },
        ).json()
        assert fit["composition"]["proposed"]["ETHUSD"] == fit["notional"]
        assert fit["historical_relationships"][0]["count"] == 167
        mark = overview["account"]["positions"][0]["notional"]
        shocked = client.get("/experience/shock?symbol=BTCUSD&move=-0.2").json()
        assert shocked["pnl"] == -0.2 * mark
        assert shocked["remaining_equity"] == overview["account"]["equity"] + shocked["pnl"]
        day = client.get("/experience/shock-presets").json()["presets"]["BTCUSD"][0]
        stress = client.get(f"/experience/historical-stress?day={day}").json()
        assert stress["rows"][item["strategy_instance_id"]] is not None
        options = client.get("/experience/reduction/options").json()
        assert {o["kind"] for o in options["options"]} == {"trim", "close"}
        assert options["snapshot_id"] == client.get("/experience/guardian").json()["snapshot_id"]
        close = client.post("/experience/reduction/preview?kind=close").json()["suggestion"]
        assert close["gross_after"] == 0
        assert close["estimated_cost"] > 0
        strategy = item["strategy_instance_id"]
        params = {"revision": overview["snapshot_id"], "percent": 75, "target": strategy}
        cut = client.get("/experience/reduction/quote", params=params).json()["suggestion"]
        assert cut["cuts"] == {strategy: paper.account()["positions"][0]["contracts"] * 75 // 100}
        assert client.get("/experience/guardian").json()["snapshot_id"] == overview["snapshot_id"]
        distribution = client.get("/experience/analytics").json()
        assert (
            sum(b["body"] + b["tail"] for b in distribution["distribution"])
            == distribution["count"]
        )
        assert client.get("/experience/relationships?minutes=15&days=3").status_code == 200
        assert client.get("/experience/research").json()["items"][0]["id"] == strategy
        comparison = client.get(
            "/experience/shock",
            params={
                "symbol": "BTCUSD",
                "move": -0.2,
                "kind": "trim",
                "revision": cut["snapshot_id"],
                "percent": 75,
                "target": strategy,
                "second_move": 0.1,
            },
        ).json()
        assert isclose(comparison["mitigated_pnl"], -0.2 * cut["gross_after"], abs_tol=1e-10)
        assert (
            client.get(
                "/experience/shock?symbol=BTCUSD&move=-0.2&revision=stale&kind=trim"
            ).status_code
            == 409
        )
        assert cut["after"] < cut["before"]
        before = paper.account()["positions"][0]["contracts"]
        payload = {"snapshot_id": cut["snapshot_id"], "percent": 75, "target": strategy}
        receipt = client.post("/experience/reduction/approve", json=payload).json()
        measured = client.get("/experience/guardian").json()
        assert receipt["actual_es"] == measured["report"]["es95"]
        assert receipt["actual_gross"] == sum(
            abs(p["notional"]) for p in measured["account"]["positions"]
        )
        assert receipt["actual_cost"] > 0
        assert receipt["entries_paused"] == [strategy]
        assert client.get("/experience/reduction/audit").json()["items"] == [receipt]
        assert (
            client.post(
                "/experience/reduction/approve", json={**payload, "percent": 50}
            ).status_code
            == 409
        )
        assert receipt["fills"]
        assert client.post("/experience/reduction/approve", json=payload).json() == receipt
        assert (
            paper.account()["positions"][0]["contracts"]
            == before - receipt["fills"][0]["contracts"]
        )
        reset = client.post("/experience/reset").json()
        fresh = client.get("/experience/guardian").json()
        assert fresh["session_id"] == reset["session_id"] != overview["session_id"]
        assert fresh["account"]["positions"] == []
        assert fresh["instances"] == [] and fresh["fill_count"] == 0
        assert fresh["account"]["equity"] == fresh["account"]["initial_capital"]
        assert client.get("/experience/market").json()["state"] == "paused"
        assert client.get("/experience/reduction/audit").json()["items"] == [receipt]


def test_indicator_preview_is_prior_history_and_side_effect_free(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from guardian_api.catalog import Catalog
    from guardian_api.custom_rules import templates
    from guardian_api.main import create_app
    from guardian_api.settings import Settings

    settings = Settings(
        _env_file=None,
        GUARDIAN_MARKET_EXPERIENCE=True,
        GUARDIAN_MARKET_DB_PATH=tmp_path / "market.db",
        GUARDIAN_DB_PATH=tmp_path / "desk.db",
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        client.post("/experience/control", json={"action": "pause"}).raise_for_status()
        before = client.get("/experience/guardian").json()["snapshot_id"]
        config = templates()["momentum"]
        config["entry"]["operator"] = "above"
        rows = client.post("/experience/indicator-preview", json=config).json()["rows"]
        tape = Recording()
        assert len(rows) == 96
        for row in rows:
            index = (row["ts"] - tape.start) // STEP
            bars = tape.bars["BTCUSD"]
            expected = bars[index].close / bars[index - 24].close - 1
            assert isclose(row["values"]["momentum"], expected)
            assert row["entry"] == (expected > 0.01)
        assert rows[-1]["ts"] == tape.opening - STEP
        assert client.get("/experience/guardian").json()["snapshot_id"] == before


def test_scenario_comparison_keeps_both_strategies_on_each_arm(tmp_path: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from guardian_api.experience import experience_router

    desk = ExperienceDesk(
        MarketStore(tmp_path / "market.db"), tmp_path / "paper.db", Recording(synthetic=True)
    )
    desk.recover()
    app = FastAPI()
    app.include_router(experience_router(desk))
    with TestClient(app) as client:
        base = "/experience/historical-library"
        scenario = client.get(base).json()["items"][0]
        setup = {
            "checksum": scenario["checksum"],
            "capital": 10000,
            "strategy": "btc-breakout",
            "second_strategy": "btc-momentum",
        }
        replay = client.post(base + "/replay", json=setup).json()
        eligible = next(f for f in replay["frames"][:-1] if min(f["strategies"].values()) >= 2)
        approval = {**setup, "decision_at": eligible["time"], "approved": True}
        result = client.post(base + "/experiment", json=approval).json()
        assert result["off"] == replay
        assert result["on"].get("second_strategy") == setup["second_strategy"]
        assert result["on"]["frames"][0] == replay["frames"][0]
        assert len(result["on"]["interventions"]) == 2
        assert client.post(base + "/experiment", json=approval).json() == result
