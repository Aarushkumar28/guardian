"""Tests for the position ledger, MANUAL attribution and exposure vectors."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest
from numpy.testing import assert_allclose

from guardian_risk.ledger import (
    MANUAL_STRATEGY_ID,
    StrategyExposure,
    derive_manual_positions,
    exposure_vectors,
    net_by_symbol,
    positions_from_fills,
    resolve_strategy_id,
)
from guardian_risk.models import (
    Fill,
    Instrument,
    InstrumentKind,
    MarketState,
    Position,
    Side,
)

NOW = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
EXPIRY = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)


def btc_perp() -> Instrument:
    return Instrument(symbol="BTCUSD", underlying="BTC", kind=InstrumentKind.PERP, multiplier=1.0)


def eth_perp() -> Instrument:
    return Instrument(symbol="ETHUSD", underlying="ETH", kind=InstrumentKind.PERP, multiplier=1.0)


def btc_call() -> Instrument:
    return Instrument(
        symbol="C-BTC-100000-010326",
        underlying="BTC",
        kind=InstrumentKind.CALL,
        strike=100_000,
        expiry=EXPIRY,
        multiplier=0.001,
    )


def market() -> MarketState:
    return MarketState(
        ts=NOW,
        spot={"BTC": 100_000.0, "ETH": 4_000.0},
        atm_iv={"BTC": 0.55, "ETH": 0.70},
        rate=0.04,
    )


def fill(
    fill_id: str,
    strategy_id: str | None,
    instrument: Instrument,
    side: Side,
    size: float,
    price: float,
) -> Fill:
    return Fill(
        id=fill_id,
        ts=NOW,
        strategy_id=strategy_id,
        instrument=instrument,
        side=side,
        size=size,
        price=price,
    )


def test_resolve_strategy_id_normalises_missing_values() -> None:
    assert resolve_strategy_id(None) == MANUAL_STRATEGY_ID
    assert resolve_strategy_id("") == MANUAL_STRATEGY_ID
    assert resolve_strategy_id("   ") == MANUAL_STRATEGY_ID
    assert resolve_strategy_id(" s-btc ") == "s-btc"


def test_unattributed_fills_land_in_manual() -> None:
    positions = positions_from_fills(
        [
            fill("f1", None, btc_perp(), Side.BUY, 1.0, 100_000),
            fill("f2", "  ", eth_perp(), Side.SELL, 2.0, 4_000),
        ]
    )
    assert {position.strategy_id for position in positions} == {MANUAL_STRATEGY_ID}
    assert {position.instrument.symbol for position in positions} == {"BTCUSD", "ETHUSD"}


def test_average_price_and_netting() -> None:
    positions = positions_from_fills(
        [
            fill("f1", "s-a", btc_perp(), Side.BUY, 2.0, 100_000),
            fill("f2", "s-a", btc_perp(), Side.BUY, 1.0, 103_000),
            fill("f3", "s-a", btc_perp(), Side.SELL, 0.5, 101_000),
        ]
    )
    assert len(positions) == 1
    position = positions[0]
    assert position.strategy_id == "s-a"
    assert position.size == pytest.approx(2.5)
    assert position.avg_price == pytest.approx((2 * 100_000 + 1 * 103_000) / 3)


def test_flip_sets_new_average_and_offsetting_fill_closes() -> None:
    flipped = positions_from_fills(
        [
            fill("f1", "s-a", btc_perp(), Side.BUY, 1.0, 100_000),
            fill("f2", "s-a", btc_perp(), Side.SELL, 2.0, 90_000),
        ]
    )
    assert flipped[0].size == pytest.approx(-1.0)
    assert flipped[0].avg_price == pytest.approx(90_000)

    closed = positions_from_fills(
        [
            fill("f1", "s-a", btc_perp(), Side.BUY, 1.0, 100_000),
            fill("f2", "s-a", btc_perp(), Side.SELL, 1.0, 90_000),
        ]
    )
    assert closed == []


def test_net_by_symbol_ignores_strategy_attribution() -> None:
    positions = [
        Position(strategy_id="s-a", instrument=btc_perp(), size=2.0, avg_price=100_000),
        Position(strategy_id="s-b", instrument=btc_perp(), size=-0.5, avg_price=101_000),
        Position(strategy_id=None, instrument=eth_perp(), size=3.0, avg_price=4_000),
    ]
    assert net_by_symbol(positions) == pytest.approx({"BTCUSD": 1.5, "ETHUSD": 3.0})


def test_manual_is_account_net_minus_attributed_in_testnet() -> None:
    account = [Position(strategy_id=None, instrument=btc_perp(), size=3.0, avg_price=100_000)]
    attributed = [
        Position(strategy_id="s-a", instrument=btc_perp(), size=1.0, avg_price=99_000),
        Position(strategy_id="s-b", instrument=btc_perp(), size=0.5, avg_price=101_000),
        Position(strategy_id=MANUAL_STRATEGY_ID, instrument=btc_perp(), size=9.0, avg_price=1),
    ]
    manual = derive_manual_positions(account, attributed, mode="testnet")
    assert len(manual) == 1
    assert manual[0].strategy_id == MANUAL_STRATEGY_ID
    assert manual[0].size == pytest.approx(1.5)
    assert manual[0].avg_price == pytest.approx(100_000)


def test_manual_derivation_is_empty_in_replay() -> None:
    account = [Position(strategy_id=None, instrument=btc_perp(), size=3.0, avg_price=100_000)]
    assert derive_manual_positions(account, [], mode="replay") == []


def test_manual_derivation_validates_mode() -> None:
    with pytest.raises(ValueError, match="mode"):
        derive_manual_positions([], [], mode="backtest")


def test_perp_exposure_is_linear_and_normalised() -> None:
    positions = [
        Position(
            strategy_id="s-trend",
            instrument=btc_perp(),
            size=2.0,
            avg_price=100_000,
        )
    ]
    exposures = exposure_vectors(positions, market(), allocations={"s-trend": 200_000})
    assert len(exposures) == 1
    exposure = exposures[0]
    btc = exposure.by_underlying["BTC"]
    assert btc.dollar_delta == pytest.approx(200_000)
    assert btc.dollar_gamma == 0
    assert btc.dollar_vega == 0
    assert btc.theta == 0
    assert_allclose(exposure.vector()[:4], np.array([1.0, 0.0, 0.0, 0.0]))


def test_option_exposure_matches_bs_and_is_short_vega() -> None:
    positions = [
        Position(strategy_id="s-btc-short-vol", instrument=btc_call(), size=-10.0, avg_price=5_000)
    ]
    exposures = exposure_vectors(positions, market(), allocations={"s-btc-short-vol": 100_000})
    exposure = exposures[0]
    btc = exposure.by_underlying["BTC"]
    assert btc.dollar_delta < 0
    assert btc.dollar_gamma < 0
    assert btc.dollar_vega < 0
    assert btc.theta > 0
    vector = exposure.vector()
    assert vector.shape == (8,)
    assert vector[0] == pytest.approx(btc.dollar_delta / 100_000)
    assert_allclose(exposure.by_underlying["ETH"].vector(), np.zeros(4))


def test_exposure_vectors_are_sorted_and_zero_for_unused_underlying() -> None:
    positions = [
        Position(strategy_id="s-eth", instrument=eth_perp(), size=1.0, avg_price=4_000),
        Position(strategy_id="s-btc", instrument=btc_perp(), size=1.0, avg_price=100_000),
    ]
    exposures = exposure_vectors(
        positions, market(), allocations={"s-eth": 4_000, "s-btc": 100_000}
    )
    assert [exposure.strategy_id for exposure in exposures] == ["s-btc", "s-eth"]
    assert all(exposure.vector().shape == (8,) for exposure in exposures)
    assert exposures[0].by_underlying["ETH"].dollar_delta == 0
    assert exposures[1].by_underlying["BTC"].dollar_delta == 0


def test_zero_allocation_yields_zero_normalised_vector() -> None:
    position = Position(strategy_id="s-a", instrument=btc_perp(), size=1.0, avg_price=100_000)
    exposure = exposure_vectors([position], market(), allocations={"s-a": 0.0})[0]
    assert_allclose(exposure.vector(), np.zeros(8))
    assert exposure.by_underlying["BTC"].dollar_delta == pytest.approx(100_000)


def test_missing_allocation_defaults_to_one() -> None:
    position = Position(strategy_id="s-a", instrument=btc_perp(), size=1.0, avg_price=100_000)
    exposure = exposure_vectors([position], market(), allocations={})[0]
    assert exposure.allocation == 1.0


def test_theta_is_converted_to_per_day() -> None:
    from guardian_risk.bs import bs_greeks

    position = Position(strategy_id="s-a", instrument=btc_call(), size=1.0, avg_price=5_000)
    exposure = exposure_vectors([position], market())[0]
    tau = (EXPIRY - NOW).total_seconds() / (365 * 86_400)
    theta_per_year = float(bs_greeks(100_000, 100_000, tau, 0.55, 0.04).theta)
    expected = theta_per_year * 0.001 / 365
    assert isinstance(exposure, StrategyExposure)
    assert exposure.by_underlying["BTC"].theta == pytest.approx(expected)
