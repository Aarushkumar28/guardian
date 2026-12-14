"""Manual and strategy fills drive one paper ledger and the next risk check."""

from pathlib import Path

from fastapi.testclient import TestClient
from test_historical_paper import END, START, fixture, post

from guardian_api.catalog import Catalog
from guardian_api.main import create_app


def test_manual_and_strategy_fills_share_one_portfolio(tmp_path: Path) -> None:
    settings, datasets = fixture(tmp_path)
    with TestClient(create_app(settings, catalog=Catalog(k=120))) as client:
        synthetic_before = client.get("/portfolio").json()
        assert client.get("/paper-portfolio/risk").json()["report"] is None
        session = post(
            client, "/historical-paper/sessions", {"datasets": datasets, "start": START, "end": END}
        )
        sub = post(
            client,
            "/historical-paper/subscriptions",
            {
                "strategy_id": "alpha-trend-btc",
                "allocated_capital": 10000,
                "config": {"fast": 2, "slow": 3},
                "request_id": "unified-ema",
            },
        )
        post(client, f"/historical-paper/subscriptions/{sub['id']}/control", {"action": "start"})

        def step(count: int) -> None:
            current = client.get("/historical-paper/session").json()
            post(
                client,
                "/historical-paper/session/control",
                {
                    "action": "step",
                    "session_id": session["id"],
                    "cursor": current["cursor"],
                    "count": count,
                },
            )

        step(1)
        first = client.get("/paper-portfolio/risk").json()
        assert first["report"]["es95"] == 0
        buy = {"symbol": "BTCUSD", "side": "buy", "contracts": 100}
        check = post(client, "/paper-portfolio/preflight", buy)
        order = {**buy, "snapshot_id": check["snapshot_id"], "idempotency_key": "unified-fill-001"}
        fill = post(client, "/paper-portfolio/orders", order)
        repeated = client.post("/paper-portfolio/orders", json=order)
        assert repeated.headers["Idempotent-Replay"] == "true" and repeated.json() == fill
        assert (
            client.post(
                "/paper-portfolio/orders",
                json={
                    **order,
                    "idempotency_key": "unified-stale-002",
                },
            ).json()["code"]
            == "snapshot_changed"
        )
        second = client.get("/paper-portfolio/risk").json()
        assert second["report"]["es95"] == check["es_after"] > 0
        listing = client.get("/paper-portfolio/marketplace-fit").json()["items"]["alpha-trend-btc"]
        assert listing["snapshot_id"] == second["snapshot_id"]
        assert listing["es_before"] == second["report"]["es95"]
        assert abs(sum(listing["contributions"].values()) - listing["es_after"]) < 1e-8
        assert all(
            abs(sum(row["strategy_pnl"].values()) - row["pnl_after"]) < 1e-8
            for row in listing["stress"]
        )
        assert second["fill_count"] == 1
        assert [p["strategy_id"] for p in second["account"]["positions"]] == ["MANUAL"]
        assert second["account"]["unallocated"] < 40000

        step(4)
        mixed = client.get("/paper-portfolio/risk").json()
        assert mixed["fill_count"] == 2
        assert mixed["report"]["es95"] > second["report"]["es95"]
        assert {p["strategy_id"] for p in mixed["account"]["positions"]} == {
            "MANUAL",
            "alpha-trend-btc",
        }
        assert abs(mixed["account"]["reconciliation_error"]) < 1e-8
        assert client.get("/historical-paper/account").json() == mixed["account"]
        assert client.get("/portfolio").json() == synthetic_before
        assert client.get("/paper-orders").json()["items"] == []

        sell = {**buy, "side": "sell"}
        reduced = post(client, "/paper-portfolio/preflight", sell)
        assert reduced["es_before"] == mixed["report"]["es95"] > reduced["es_after"]
        exit_order = {
            **sell,
            "snapshot_id": reduced["snapshot_id"],
            "idempotency_key": "unified-exit-001",
        }
        post(client, "/kill", {"reason": "fixture"})
        assert (
            client.post("/paper-portfolio/orders", json=exit_order).json()["code"] == "kill_switch"
        )
        post(client, "/unkill", {"note": "fixture"})
        post(client, "/paper-portfolio/orders", exit_order)
        final = client.get("/paper-portfolio/risk").json()
        assert final["report"]["es95"] == reduced["es_after"]
        assert final["fill_count"] == 3
        assert [p["strategy_id"] for p in final["account"]["positions"]] == ["alpha-trend-btc"]
        assert abs(final["account"]["reconciliation_error"]) < 1e-8

    with TestClient(create_app(settings, catalog=Catalog(k=120))) as reopened:
        assert reopened.get("/paper-portfolio/risk").json() == final


def test_marketplace_fit_uses_current_book_without_reserving_capital(tmp_path: Path) -> None:
    settings, datasets = fixture(tmp_path)
    path = "/paper-portfolio/marketplace-fit"
    intent = {"strategy_id": "alpha-trend-btc", "allocated_capital": 10000, "config": {}}
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        assert post(client, path, intent)["status"] == "paper_session_required"
        session = post(
            client, "/historical-paper/sessions", {"datasets": datasets, "start": START, "end": END}
        )
        post(
            client,
            "/historical-paper/session/control",
            {
                "action": "step",
                "session_id": session["id"],
                "cursor": session["cursor"],
                "count": 1,
            },
        )
        before = client.get("/paper-portfolio/risk").json()
        card = client.get(path).json()["items"]["alpha-trend-btc"]
        detail = post(client, path, intent)
        assert card == detail
        assert detail["status"] == "estimated"
        assert detail["snapshot_id"] == before["snapshot_id"]
        assert detail["es_before"] == before["report"]["es95"]
        assert detail["delta_usd"] == detail["es_after"] - detail["es_before"] > 0
        assert detail["notional"] > 0
        larger = post(client, path, {**intent, "allocated_capital": 20000})
        assert larger["delta_usd"] > detail["delta_usd"]
        assert client.get("/paper-portfolio/risk").json() == before
        assert client.get("/historical-paper/subscriptions").json()["items"] == []
