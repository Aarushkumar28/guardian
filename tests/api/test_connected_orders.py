import hashlib
import hmac
import json
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import Request

from guardian_api.connected_orders import DemoJournal, Intent, approve, reconcile_order, review
from guardian_api.delta_demo import DEMO_ORIGIN, DeltaDemo, authorize_demo
from guardian_api.desk import DeskError
from guardian_api.experience import ExperienceDesk, Recording
from guardian_api.main import create_app
from guardian_api.market_data import MarketStore
from guardian_api.settings import Settings


class ExchangeFixture:
    def __init__(self) -> None:
        self.position = 0
        self.orders: list[dict[str, Any]] = []
        self.state = "open"
        self.filled = 0
        self.stale = False
        self.existing_order = False
        self.failure = ""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(DEMO_ORIGIN + "/")
        path = request.url.path
        if "api-key" in request.headers:
            signed = (
                request.method.encode()
                + request.headers["timestamp"].encode()
                + request.url.raw_path
                + request.content
            )
            assert (
                request.headers["signature"]
                == hmac.new(b"fixture-secret", signed, hashlib.sha256).hexdigest()
            )
        if path.startswith("/v2/products/"):
            symbol = path.split("/")[-1]
            result: Any = {
                "id": 1 if symbol == "BTCUSD" else 2,
                "symbol": symbol,
                "contract_type": "perpetual_futures",
                "notional_type": "vanilla",
                "quoting_asset": {"symbol": "USD"},
                "settling_asset": {"symbol": "USD"},
                "contract_unit_currency": symbol[:3],
                "contract_value": "0.001",
                "tick_size": "0.5",
                "state": "live",
                "trading_status": "operational",
                "taker_commission_rate": "0.0005",
                "position_size_limit": 1000,
            }
        elif path.startswith("/v2/tickers/"):
            symbol = path.split("/")[-1]
            mark = 60000 if symbol == "BTCUSD" else 2500
            result = {
                "symbol": symbol,
                "product_id": 1 if symbol == "BTCUSD" else 2,
                "mark_price": str(mark),
                "quotes": {"best_bid": mark - 0.5, "best_ask": mark + 0.5},
                "timestamp": int(datetime.now(UTC).timestamp()) - (120 if self.stale else 0),
            }
        elif path == "/v2/positions/margined":
            result = [{"product_id": 1, "size": self.position}] if self.position else []
        elif path == "/v2/positions":
            result = {
                "size": self.position if request.url.params["product_id"] == "1" else 0,
                "entry_price": "60000",
            }
        elif path == "/v2/orders" and request.method == "GET":
            result = [{"id": 99}] if self.existing_order else []
        elif path == "/v2/orders" and request.method == "POST":
            self.orders.append(json.loads(request.content))
            if self.failure == "timeout":
                raise httpx.ReadTimeout("fixture", request=request)
            if self.failure == "reject":
                return httpx.Response(
                    400, json={"success": False, "error": {"code": "insufficient_margin"}}
                )
            result = self.order()
        elif path == "/v2/orders" and request.method == "DELETE":
            assert (
                json.loads(request.content)["client_order_id"] == self.orders[-1]["client_order_id"]
            )
            self.state = "cancelled"
            result = self.order()
        elif path.startswith("/v2/orders/client_order_id/"):
            result = self.order()
        elif path == "/v2/history/candles":
            assert request.url.params["resolution"] == "5m"
            end = int(request.url.params["end"])
            start = int(request.url.params["start"])
            result = [
                {"time": stamp, "close": 62000 if stamp == end - 300 else 60000}
                for stamp in range(start, end, 300)
            ]
        elif path == "/v2/fills":
            result = [
                {"id": "fill1", "order_id": 2_182_000_001, "size": self.filled, "price": "60000.5"}
            ]
        else:
            raise AssertionError(path)
        return httpx.Response(200, json={"success": True, "result": result})

    def order(self) -> dict[str, Any]:
        body = self.orders[-1]
        return {
            **body,
            "id": 2_182_000_001,
            "state": self.state,
            "unfilled_size": body["size"] - self.filled,
        }


def setup(tmp_path: Path) -> tuple[Settings, DemoJournal, Request, Intent]:
    settings = Settings(
        _env_file=None,
        GUARDIAN_MODE="testnet",
        DELTA_API_KEY="key",
        DELTA_API_SECRET="fixture-secret",
        DELTA_DEMO_ORDERS=True,
        DELTA_DEMO_ACCESS_TOKEN="access-token-fixture",
    )
    journal = DemoJournal(tmp_path / "demo.db", "demo-account")
    state = SimpleNamespace(desk=SimpleNamespace(lock=RLock(), settings={"kill_switch": False}))
    request = Request({"type": "http", "app": SimpleNamespace(state=state)})
    intent = Intent(
        symbol="BTCUSD", side="buy", contracts=100, loss_limit=2500, concentration_limit=100
    )
    return settings, journal, request, intent


def test_signed_approval_resize_cancel_and_reconciliation(tmp_path: Path) -> None:
    settings, journal, request, intent = setup(tmp_path)
    fixture = ExchangeFixture()
    with httpx.Client(transport=httpx.MockTransport(fixture)) as client:
        delta = DeltaDemo(settings, client)
        full = review(delta, journal, intent, False)
        requested = full["decision"]["requested"]
        ceiling = (requested["es95"] + requested["estimated_cost"]) * 0.67
        quote = review(delta, journal, intent.model_copy(update={"loss_limit": ceiling}), False)
        assert quote["decision"]["decision"] == "RESIZE"
        assert quote["quantity"] == 50
        order = approve(delta, journal, quote["id"], request)
        assert order["phase"] == "working" and order["filled_contracts"] == 0
        assert order["exchange_id"] == 2_182_000_001
        assert "reconciled_risk" not in order
        assert approve(delta, journal, quote["id"], request) == order
        assert len(fixture.orders) == 1 and fixture.orders[0]["size"] == 50
        with pytest.raises(DeskError, match="reconciliation_required"):
            approve(delta, journal, full["id"], request)
        fixture.filled = 10
        reconcile_order(delta, order)
        assert not order["position_verified"]
        assert "reconciled_risk" not in order
        fixture.position = 10
        reconcile_order(delta, order)
        assert order["position_verified"] and order["phase"] == "working"
        assert order["reconciled_risk"]["es95"] > 0
        delta.call("DELETE", "/v2/orders", body={"product_id": 1, "client_order_id": order["id"]})
        reconcile_order(delta, order)
        assert order["exchange_state"] == "cancelled" and order["phase"] == "reconciled"


@pytest.mark.parametrize("failure, phase", [("timeout", "unconfirmed"), ("reject", "rejected")])
def test_submit_never_retries_uncertain_or_rejected_quotes(
    tmp_path: Path, failure: str, phase: str
) -> None:
    settings, journal, request, intent = setup(tmp_path)
    fixture = ExchangeFixture()
    fixture.failure = failure
    with httpx.Client(transport=httpx.MockTransport(fixture)) as client:
        delta = DeltaDemo(settings, client)
        quote = review(delta, journal, intent, False)
        assert approve(delta, journal, quote["id"], request)["phase"] == phase
        assert approve(delta, journal, quote["id"], request)["phase"] == phase
        assert len(fixture.orders) == 1


def test_fails_closed_on_stale_positions_public_access_and_kill_switch(tmp_path: Path) -> None:
    settings, journal, request, intent = setup(tmp_path)
    with pytest.raises(DeskError, match="disabled"):
        authorize_demo(settings.model_copy(update={"public_deployment": True}), "Bearer bad")
    with pytest.raises(DeskError, match="access_required"):
        authorize_demo(settings, "Bearer bad")
    authorize_demo(settings, "Bearer access-token-fixture")
    fixture = ExchangeFixture()
    with httpx.Client(transport=httpx.MockTransport(fixture)) as client:
        delta = DeltaDemo(settings, client)
        quote = review(delta, journal, intent, False)
        fixture.stale = True
        with pytest.raises(DeskError, match="stale_or_mismatched"):
            approve(delta, journal, quote["id"], request)
        fixture.stale = False
        fixture.position = 3
        with pytest.raises(DeskError, match="portfolio_changed"):
            approve(delta, journal, quote["id"], request)
        fixture.position = 0
        request.app.state.desk.settings["kill_switch"] = True
        with pytest.raises(DeskError, match="decision_changed"):
            approve(delta, journal, quote["id"], request)
        assert not fixture.orders


def test_reduce_only_never_reverses_the_position(tmp_path: Path) -> None:
    settings, journal, request, intent = setup(tmp_path)
    fixture = ExchangeFixture()
    fixture.position = 40
    with httpx.Client(transport=httpx.MockTransport(fixture)) as client:
        delta = DeltaDemo(settings, client)
        trim = intent.model_copy(update={"side": "sell", "reduce_only": True})
        quote = review(delta, journal, trim, False)
        assert quote["quantity"] == 25
        assert quote["decision"]["projected"]["es95"] < quote["decision"]["before"]["es95"]
        approve(delta, journal, quote["id"], request)
        assert fixture.orders[0]["reduce_only"] is True
        assert fixture.orders[0]["size"] == 25


def test_public_application_does_not_mount_private_routes(tmp_path: Path) -> None:
    settings, _, _, _ = setup(tmp_path)
    public = create_app(settings.model_copy(update={"public_deployment": True}))
    private = create_app(settings)
    assert "/delta-demo/connection" in public.openapi()["paths"]
    assert "/delta-demo/account" not in public.openapi()["paths"]
    assert "/delta-demo/orders/{order_id}/approve" not in public.openapi()["paths"]
    assert "/delta-demo/orders/{order_id}/approve" in private.openapi()["paths"]


def test_marketplace_signal_is_evaluated_on_finalized_testnet_history(tmp_path: Path) -> None:
    settings, journal, request, intent = setup(tmp_path)
    fixture = ExchangeFixture()
    desk = ExperienceDesk(
        MarketStore(tmp_path / "market.db"), tmp_path / "paper.db", Recording(synthetic=True)
    )
    desk.recover()
    with httpx.Client(transport=httpx.MockTransport(fixture)) as client:
        delta = DeltaDemo(settings, client)
        signal = intent.model_copy(update={"strategy_id": "btc-momentum"})
        quote = review(delta, journal, signal, False, paper=desk)
        assert quote["signal_time"] % 300 == 0 and not fixture.orders
        approve(delta, journal, quote["id"], request)
        assert len(fixture.orders) == 1
        fixture.position = 1
        with pytest.raises(DeskError, match="signal_position_conflict"):
            review(delta, journal, signal, False, paper=desk)


def test_block_never_submits_and_oversized_order_is_bounded(tmp_path: Path) -> None:
    settings, journal, request, intent = setup(tmp_path)
    fixture = ExchangeFixture()
    with httpx.Client(transport=httpx.MockTransport(fixture)) as client:
        delta = DeltaDemo(settings, client)
        blocked = review(
            delta, journal, intent.model_copy(update={"concentration_limit": 50}), False
        )
        assert blocked["decision"]["decision"] == "BLOCK"
        with pytest.raises(DeskError, match="quote_ineligible"):
            approve(delta, journal, blocked["id"], request)
        assert not fixture.orders
        large = review(delta, journal, intent.model_copy(update={"contracts": 200}), False)
        assert large["decision"]["decision"] == "RESIZE"
        assert large["quantity"] == 100
        approve(delta, journal, large["id"], request)
        assert len(fixture.orders) == 1 and fixture.orders[0]["size"] == 100


def test_immediate_order_crosses_the_book_with_a_fixed_limit(tmp_path: Path) -> None:
    settings, journal, request, intent = setup(tmp_path)
    fixture = ExchangeFixture()
    with httpx.Client(transport=httpx.MockTransport(fixture)) as client:
        delta = DeltaDemo(settings, client)
        immediate = Intent.model_validate(
            {**intent.model_dump(), "contracts": 1, "immediate_or_cancel": True}
        )
        quote = review(delta, journal, immediate, False)
        assert quote["quantity"] == 1 and float(quote["limit_price"]) > 60_000.5
        assert quote["expires_at"] - quote["quoted_at"] == 180
        order = approve(delta, journal, quote["id"], request)
        assert order["exchange_state"] == "open"
        assert fixture.orders[0]["time_in_force"] == "ioc"
        assert fixture.orders[0]["limit_price"] == quote["limit_price"]
        fixture.filled = 1
        fixture.position = 1
        fixture.state = "closed"
        reconcile_order(delta, order)
        assert order["position_verified"] and order["reconciled_risk"]["net_exposure"] == 60
