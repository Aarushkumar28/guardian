"""Preflight uses the frozen scenarios and never records an order or decision."""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from guardian_api.catalog import Catalog
from guardian_api.contracts import Preflight
from guardian_api.desk import Desk
from guardian_api.preflight import preflight
from guardian_api.settings import Settings
from guardian_api.store import Store
from guardian_risk.models import Instrument, InstrumentKind, Position
from guardian_risk.snapshot import snapshot


def test_preflight_matches_snapshot_and_preserves_state(tmp_path: Path) -> None:
    store = Store(tmp_path / "pf.db")
    desk = Desk(store, Catalog(k=3000), Settings(_env_file=None))
    tick = desk.catalog.risk_tick(0)
    before = store.connection.total_changes
    request = Preflight(symbol="BTC-PERP", side="buy", size=Decimal(".001"))
    result = preflight(desk, request)
    candidate = Position(
        strategy_id="MANUAL",
        instrument=Instrument(symbol="BTC-PERP", underlying="BTC", kind=InstrumentKind.PERP),
        size=0.001,
        avg_price=0,
    )
    expected = snapshot(
        [*tick.book, candidate],
        tick.market,
        42,
        scenarios=tick.snapshot.context.scenarios,
        total_budget=tick.snapshot.budget,
    )
    assert result["es_after"] == expected.report.es95
    assert result["es_before"] == tick.snapshot.report.es95
    assert result["verdict"] == "fits"
    assert result["largest_fitting_size"] == 0.001
    assert result["advisory"] and result["simulated"] and not result["forwarded"]
    assert all(p["empirical"] is None and p["n_unit"] == "days" for p in result["overlap"])
    assert store.connection.total_changes == before
    big = preflight(desk, Preflight(symbol="BTC-PERP", side="buy", size=Decimal("2")))
    assert big["verdict"] == "too_big"
    assert big["largest_fitting_size"] < 2
    desk.settings["kill_switch"] = True
    assert preflight(desk, request)["reason_code"] == "kill_switch"
    desk.settings["kill_switch"] = False
    assert (
        preflight(desk, Preflight(symbol="UNKNOWN", side="buy", size=Decimal("1")))["reason_code"]
        == "unsupported_instrument"
    )
    original = desk.catalog.risk_tick
    low = replace(
        tick,
        snapshot=replace(
            tick.snapshot, report=tick.snapshot.report.model_copy(update={"confidence": "low"})
        ),
    )
    desk.catalog.risk_tick = lambda index: low
    assert preflight(desk, request)["reason_code"] == "low_confidence"
    invalid = replace(
        tick,
        snapshot=replace(
            tick.snapshot, report=tick.snapshot.report.model_copy(update={"coverage_valid": False})
        ),
    )
    desk.catalog.risk_tick = lambda index: invalid
    assert preflight(desk, request)["reason_code"] == "insufficient_stress_coverage"
    desk.catalog.risk_tick = original
    store.close()


@pytest.mark.parametrize("size", ["0", "-1", "NaN", "Infinity", "0.0000001"])
def test_preflight_rejects_invalid_sizes(size: str) -> None:
    with pytest.raises(ValueError):
        Preflight(symbol="BTC-PERP", side="buy", size=size)
