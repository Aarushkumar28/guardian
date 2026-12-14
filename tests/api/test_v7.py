import hashlib
import hmac
from pathlib import Path

import httpx

from guardian_api.decision_explorer import DecisionInput, evaluate
from guardian_api.delta_demo import DEMO_ORIGIN, demo_connection
from guardian_api.experience import ExperienceDesk, Recording
from guardian_api.market_data import MarketStore
from guardian_api.settings import Settings
from guardian_api.unified_paper import read_book


def test_authenticated_reads_are_verified_and_disabled_for_public_deployment() -> None:
    sent = []

    def exchange(request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(DEMO_ORIGIN + "/")
        assert request.method == "GET"
        stamp = request.headers["timestamp"]
        assert (
            request.headers["signature"]
            == hmac.new(
                b"demo-fixture-secret", ("GET" + stamp + request.url.path).encode(), hashlib.sha256
            ).hexdigest()
        )
        sent.append(request.url.path)
        return httpx.Response(
            200,
            json={"success": request.url.path.endswith("/balances"), "result": {"private": True}},
        )

    settings = Settings(
        _env_file=None,
        GUARDIAN_MODE="testnet",
        DELTA_API_KEY="demo-fixture-key",
        DELTA_API_SECRET="demo-fixture-secret",
    )
    with httpx.Client(transport=httpx.MockTransport(exchange)) as client:
        public = demo_connection(settings.model_copy(update={"public_deployment": True}), client)
        assert public["state"] == "disabled" and not sent
        verified = demo_connection(settings, client)
        assert verified["state"] == "verified"
        assert verified["read_endpoints"] == ["balances"] and verified["checked_at"]
        assert len(sent) == 4


def test_decision_changes_when_judge_changes_the_loss_limit(tmp_path: Path) -> None:
    desk = ExperienceDesk(
        MarketStore(tmp_path / "market.db"), tmp_path / "paper.db", Recording(synthetic=True)
    )
    desk.recover()
    with desk.store.open() as db:
        book = read_book(db, 0)
    intent = DecisionInput(
        symbol="BTCUSD",
        contracts=40,
        existing_contracts=0,
        loss_limit=2500,
        concentration_limit=100,
        shock=-10,
    )
    allowed = evaluate(book, intent, False)
    requested = allowed["requested"]
    risk = requested["es95"] + requested["estimated_cost"]
    assert allowed["decision"] == "ALLOW" and requested["shock_pnl"] < 0
    resized = evaluate(book, intent.model_copy(update={"loss_limit": 0.65 * risk}), False)
    assert resized["decision"] == "RESIZE" and resized["eligible_contracts"] == 20
    blocked = evaluate(book, intent.model_copy(update={"concentration_limit": 90}), False)
    assert blocked["decision"] == "BLOCK" and blocked["eligible_contracts"] == 0
    assert blocked["reason_codes"] == ["asset_concentration_limit"]
    assert evaluate(book, intent, True)["reason_codes"] == ["kill_switch"]
    with desk.store.open() as db:
        assert read_book(db, 0).revision == book.revision
