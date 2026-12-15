"""A TradingView alert can fill once, only in the paused paper account."""

from pathlib import Path

from fastapi.testclient import TestClient
from test_historical_paper import END, START, fixture, post

from guardian_api.catalog import Catalog
from guardian_api.main import create_app


def test_paused_paper_webhook_fills_once_and_honors_kill_switch(tmp_path: Path) -> None:
    settings, datasets = fixture(tmp_path)
    settings = settings.model_validate(
        {**settings.model_dump(), "paper_webhook_secret": "test-only"}
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        session = post(
            client, "/historical-paper/sessions", {"datasets": datasets, "start": START, "end": END}
        )
        configuration = client.get("/trading-bot/templates").json()["templates"]["ema"]
        configuration["indicators"][0]["period"] = 2
        configuration["indicators"][1]["period"] = 3
        bot = post(client, "/trading-bot", configuration)["strategy_id"]
        assert post(client, f"/trading-bot/{bot}/versions", {})["valid"]
        sub = post(
            client,
            f"/trading-bot/{bot}/versions/1/activate",
            {"allocated_capital": 10000, "session_id": session["id"], "request_id": "webhook"},
        )
        control = f"/historical-paper/subscriptions/{sub['id']}/control"
        post(client, control, {"action": "pause"})
        mark = post(
            client,
            "/historical-paper/session/control",
            {"action": "step", "session_id": session["id"], "cursor": START, "count": 1},
        )
        alert = {
            "secret": "test-only",
            "subscription_id": sub["id"],
            "signal_id": "one",
            "cursor": mark["cursor"],
            "side": "buy",
        }
        path = "/paper-webhook/tradingview"
        assert client.post(path, json={**alert, "secret": "wrong"}).status_code == 403
        post(client, "/kill", {"reason": "Exercise kill switch"})
        assert client.post(path, json=alert).json()["code"] == "kill_switch"
        post(client, "/unkill", {"note": "Resume paper checks"})
        receipt = post(client, path, alert)
        assert receipt["status"] == "filled" and not receipt["forwarded"]
        assert post(client, path, alert) == receipt
        detail = client.get(f"/historical-paper/subscriptions/{sub['id']}").json()
        assert len(detail["fills"]) == 1
