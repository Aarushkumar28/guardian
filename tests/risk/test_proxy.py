"""Tests for the proxy instrument used by the trend follower."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest
from fixtures import demo_book, market
from pydantic import ValidationError

from guardian_risk.ledger import exposure_vectors
from guardian_risk.models import (
    Instrument,
    InstrumentKind,
    Position,
    ProxyParams,
)
from guardian_risk.regime import RegimeState
from guardian_risk.scenarios import ScenarioSet
from guardian_risk.tail import build_pnl_matrix

EXPIRY = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)


def proxy_instrument(
    spot_beta: float = 2.0, abs_spot_beta: float = 3.0, iv_beta: float = 4.0
) -> Instrument:
    return Instrument(
        symbol="BTC-TREND-PROXY",
        underlying="BTC",
        kind=InstrumentKind.PROXY,
        multiplier=1.0,
        proxy=ProxyParams(spot_beta=spot_beta, abs_spot_beta=abs_spot_beta, iv_beta=iv_beta),
    )


def test_proxy_requires_parameters_and_rejects_option_fields() -> None:
    with pytest.raises(ValidationError):
        Instrument(symbol="p", underlying="BTC", kind=InstrumentKind.PROXY, multiplier=1.0)
    with pytest.raises(ValidationError):
        Instrument(
            symbol="p",
            underlying="BTC",
            kind=InstrumentKind.PROXY,
            strike=100.0,
            expiry=EXPIRY,
            proxy=ProxyParams(abs_spot_beta=1.0),
        )


def test_options_reject_proxy_parameters() -> None:
    with pytest.raises(ValidationError):
        Instrument(
            symbol="c",
            underlying="BTC",
            kind=InstrumentKind.CALL,
            strike=100.0,
            expiry=EXPIRY,
            proxy=ProxyParams(abs_spot_beta=1.0),
        )


def test_perp_rejects_proxy_parameters() -> None:
    with pytest.raises(ValidationError):
        Instrument(
            symbol="BTCUSD",
            underlying="BTC",
            kind=InstrumentKind.PERP,
            proxy=ProxyParams(abs_spot_beta=1.0),
        )


def test_proxy_pnl_matches_the_documented_formula() -> None:
    shocks = np.array(
        [
            [np.log(1.10), 0.0, 0.10, 0.0],
            [np.log(0.90), 0.0, -0.05, 0.0],
        ],
        dtype=np.float64,
    )
    scenario_set = ScenarioSet(
        shocks=shocks,
        horizon_days=1.0,
        labels=("up", "down"),
        regimes=(RegimeState.CALM, RegimeState.STRESS),
        source="test",
    )
    position = Position(
        strategy_id="s-trend", instrument=proxy_instrument(), size=10.0, avg_price=0.0
    )
    values = build_pnl_matrix([position], market(), scenario_set).values[:, 0]
    # up:   (2*0.10 + 3*0.10 + 4*0.10) * 10 = 9
    # down: (2*-0.10 + 3*0.10 + 4*-0.05) * 10 = -1
    np.testing.assert_allclose(values, np.array([9.0, -1.0]))


def test_proxy_exposures_have_the_expected_signs_and_units() -> None:
    position = Position(
        strategy_id="s-trend",
        instrument=proxy_instrument(spot_beta=-0.2, abs_spot_beta=4.0, iv_beta=0.5),
        size=12_000.0,
        avg_price=0.0,
    )
    exposure = exposure_vectors([position], market(), allocations={"s-trend": 100_000})[0]
    btc = exposure.by_underlying["BTC"]
    # P&L per unit is dimensionless in the relative move, so dollar delta is
    # spot_beta * multiplier * size, with no extra spot factor.
    assert btc.dollar_delta == pytest.approx(-0.2 * 12_000.0)
    assert btc.dollar_gamma == pytest.approx(4.0 * 12_000.0 * 0.01)
    assert btc.dollar_vega == pytest.approx(0.5 * 12_000.0 * 0.01)
    assert btc.theta == 0.0


def _single_shock(position: Position, shock: list[float]) -> float:
    scenario_set = ScenarioSet(
        shocks=np.array([shock], dtype=np.float64),
        horizon_days=1.0,
        labels=("one",),
        regimes=(RegimeState.NORMAL,),
        source="test",
    )
    return float(build_pnl_matrix([position], market(), scenario_set).values[0, 0])


def test_proxy_dollar_delta_matches_the_pnl_it_produces() -> None:
    position = Position(
        strategy_id="p",
        instrument=proxy_instrument(spot_beta=1.0, abs_spot_beta=0.0, iv_beta=0.0),
        size=3.0,
        avg_price=0.0,
    )
    btc = exposure_vectors([position], market(), allocations={"p": 100_000})[0].by_underlying["BTC"]
    relative = 1e-4
    pnl = _single_shock(position, [np.log1p(relative), 0.0, 0.0, 0.0])
    assert pnl == pytest.approx(btc.dollar_delta * relative)


def test_proxy_dollar_vega_matches_the_pnl_it_produces() -> None:
    position = Position(
        strategy_id="p",
        instrument=proxy_instrument(spot_beta=0.0, abs_spot_beta=0.0, iv_beta=2.0),
        size=5.0,
        avg_price=0.0,
    )
    btc = exposure_vectors([position], market(), allocations={"p": 100_000})[0].by_underlying["BTC"]
    pnl = _single_shock(position, [0.0, 0.0, 0.01, 0.0])
    assert pnl == pytest.approx(btc.dollar_vega)


def test_demo_book_carries_the_proxy_not_a_straddle() -> None:
    trend = [position for position in demo_book() if position.strategy_id == "s-trend"]
    assert len(trend) == 1
    assert trend[0].instrument.kind is InstrumentKind.PROXY
    assert trend[0].instrument.proxy is not None
    assert trend[0].instrument.proxy.abs_spot_beta > 0
