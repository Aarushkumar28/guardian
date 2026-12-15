"""Paper entries are isolated MANUAL what-ifs, never replay orders/events."""

from pathlib import Path

import pytest

from guardian_api.catalog import Catalog
from guardian_api.contracts import PaperOrder
from guardian_api.desk import Desk, DeskError
from guardian_api.paper import place_paper_order
from guardian_api.settings import Settings
from guardian_api.store import Store
from guardian_sim.strategies import mark


def test_paper_ledger_idempotency_isolation_override_and_restart(tmp_path: Path) -> None:
    store = Store(tmp_path / "paper.db")
    desk = Desk(store, Catalog(k=3000), Settings(_env_file=None))
    tick = desk.catalog.risk_tick(0)
    state = dict(desk.state)
    book = tick.book
    body = PaperOrder(
        symbol="BTC-PERP",
        side="buy",
        size=".001",
        idempotency_key="test_key_0001",
        run_id=state["run_id"],
        tick_index=0,
    )
    result, repeated = place_paper_order(desk, body)
    assert not repeated and result["simulated"] and not result["forwarded"]
    assert result["strategy_id"] == "MANUAL" and result["suggest_only"]
    assert result["fill_price"] == mark(tick.book[0].instrument, tick.market)
    assert result["preflight"]["verdict"] == "fits" and not result["override"]
    assert result["after_trade"]["es95"] == result["preflight"]["es_after"]
    again, repeated = place_paper_order(desk, body)
    assert repeated and again == result
    with pytest.raises(DeskError, match="idempotency_conflict"):
        place_paper_order(desk, body.model_copy(update={"side": "sell"}))
    big = body.model_copy(
        update={"idempotency_key": "test_key_0002", "size": __import__("decimal").Decimal(".25")}
    )
    with pytest.raises(DeskError, match="override_confirmation_required"):
        place_paper_order(desk, big)
    override, _ = place_paper_order(desk, big.model_copy(update={"confirm_override": True}))
    assert override["override"] and override["preflight"]["verdict"] == "too_big"
    desk.settings["kill_switch"] = True
    with pytest.raises(DeskError, match="kill_switch"):
        place_paper_order(desk, body.model_copy(update={"idempotency_key": "test_key_0003"}))
    desk.settings["kill_switch"] = False
    with pytest.raises(DeskError, match="snapshot_changed"):
        place_paper_order(
            desk, body.model_copy(update={"idempotency_key": "test_key_0004", "tick_index": 1})
        )
    assert desk.state == state and desk.catalog.tick(0).book == book
    assert desk.catalog.tick(0).snapshot.report == tick.snapshot.report
    assert (
        store.events(0) == []
        and store.records("orders") == []
        and store.records("gate_decisions") == []
    )
    assert len(store.records("paper_orders")) == 2
    store.close()
    restored = Store(tmp_path / "paper.db")
    assert len(restored.records("paper_orders")) == 2
    restored.close()


def test_paper_refuses_low_confidence_even_with_override(tmp_path: Path) -> None:
    store = Store(tmp_path / "low.db")
    desk = Desk(store, Catalog(k=120), Settings(_env_file=None))
    body = PaperOrder(
        symbol="BTC-PERP",
        side="buy",
        size=".001",
        idempotency_key="test_key_0001",
        run_id=desk.state["run_id"],
        tick_index=0,
        confirm_override=True,
    )
    with pytest.raises(DeskError, match="low_confidence"):
        place_paper_order(desk, body)
    assert store.records("paper_orders") == []
    store.close()


def test_paper_http_refusals_never_leak_events(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from guardian_api.main import create_app

    with TestClient(
        create_app(
            Settings(_env_file=None, GUARDIAN_DB_PATH=tmp_path / "http.db"), catalog=Catalog(k=120)
        )
    ) as client:
        desk = client.app.state.desk
        events = desk.store.events(0)
        response = client.post(
            "/paper-orders",
            json={
                "symbol": "BTC-PERP",
                "side": "buy",
                "size": 0.001,
                "run_id": desk.state["run_id"],
                "tick_index": 0,
                "idempotency_key": "http_key_001",
                "confirm_override": True,
            },
        )
        assert response.status_code == 409 and response.json()["code"] == "low_confidence"
        assert client.post("/paper-orders", json={}).status_code == 422
        assert client.get("/paper-orders").json()["items"] == []
        assert desk.store.events(0) == events
