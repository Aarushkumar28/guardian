"""Shared deterministic fixtures for risk tests.

The book has two short-vol sellers, a trend follower modelled as a convex
long-gamma proxy instrument and two unattributed MANUAL positions: a short ETH
perp hedge and a long BTC perp that adds to the downside tail.

Candidate fixtures C (another BTC options seller) and D (another trend
follower) are used by the candidate ranking tests.
"""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np

from guardian_risk.models import (
    Instrument,
    InstrumentKind,
    MarketState,
    Position,
    ProxyParams,
)
from guardian_risk.regime import RegimeState
from guardian_risk.scenarios import ScenarioHistory, bootstrap_scenarios

NOW = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
EXPIRY = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)

TREND_SIZE = 12_000.0


def market() -> MarketState:
    return MarketState(
        ts=NOW,
        spot={"BTC": 100_000.0, "ETH": 4_000.0},
        atm_iv={"BTC": 0.55, "ETH": 0.70},
        rate=0.04,
    )


def _option(kind: InstrumentKind, underlying: str, strike: float) -> Instrument:
    return Instrument(
        symbol=f"{kind.value}-{underlying}-{strike}",
        underlying=underlying,
        kind=kind,
        strike=strike,
        expiry=EXPIRY,
        multiplier=0.001 if underlying == "BTC" else 0.01,
    )


def _perp(underlying: str) -> Instrument:
    return Instrument(
        symbol=f"{underlying}USD",
        underlying=underlying,
        kind=InstrumentKind.PERP,
        multiplier=1.0,
    )


def trend_proxy(underlying: str = "BTC") -> Instrument:
    """Convex long-gamma proxy with its own spot, abs-spot and IV parameters.

    P&L per unit = size * multiplier * (
        spot_beta * r + abs_spot_beta * |r| + iv_beta * dIV
    ) with r the relative spot move and dIV the additive IV change. The
    abs-spot term supplies convexity in either direction; the small IV beta
    keeps it a stress hedge without making it an exact mirror of short vol.
    """
    return Instrument(
        symbol=f"{underlying}-TREND-PROXY",
        underlying=underlying,
        kind=InstrumentKind.PROXY,
        multiplier=1.0,
        proxy=ProxyParams(spot_beta=0.0, abs_spot_beta=4.0, iv_beta=0.5),
    )


def demo_book() -> list[Position]:
    """Two short strangles, a long-gamma trend proxy and two MANUAL legs."""
    return [
        Position(
            strategy_id="s-btc-short-vol",
            instrument=_option(InstrumentKind.CALL, "BTC", 105_000),
            size=-3_000.0,
            avg_price=2_000,
        ),
        Position(
            strategy_id="s-btc-short-vol",
            instrument=_option(InstrumentKind.PUT, "BTC", 95_000),
            size=-3_000.0,
            avg_price=1_800,
        ),
        Position(
            strategy_id="s-eth-short-vol",
            instrument=_option(InstrumentKind.CALL, "ETH", 4_200),
            size=-5_000.0,
            avg_price=120,
        ),
        Position(
            strategy_id="s-eth-short-vol",
            instrument=_option(InstrumentKind.PUT, "ETH", 3_800),
            size=-5_000.0,
            avg_price=110,
        ),
        # Long-gamma proxy: near-flat spot delta, convex in |spot move|, long vega.
        Position(
            strategy_id="s-trend",
            instrument=trend_proxy(),
            size=TREND_SIZE,
            avg_price=0.0,
        ),
        # MANUAL: short ETH perp hedge plus long BTC perp that adds to the tail.
        Position(strategy_id=None, instrument=_perp("ETH"), size=-10.0, avg_price=4_000),
        Position(strategy_id=None, instrument=_perp("BTC"), size=1.0, avg_price=100_000),
    ]


def short_eth_hedge_book() -> list[Position]:
    """Two short strangles, long-gamma proxy and only the short ETH hedge."""
    return [position for position in demo_book() if position.instrument.symbol != "BTCUSD"]


def candidate_btc_seller() -> list[Position]:
    """Candidate C: another BTC options seller (short ATM straddle)."""
    return [
        Position(
            strategy_id="c-btc-seller",
            instrument=_option(InstrumentKind.CALL, "BTC", 100_000),
            size=-2_000.0,
            avg_price=4_300,
        ),
        Position(
            strategy_id="c-btc-seller",
            instrument=_option(InstrumentKind.PUT, "BTC", 100_000),
            size=-2_000.0,
            avg_price=4_300,
        ),
    ]


def candidate_trend() -> list[Position]:
    """Candidate D: another trend follower using the same convex proxy."""
    return [
        Position(
            strategy_id="d-trend",
            instrument=trend_proxy(),
            size=6_000.0,
            avg_price=0.0,
        ),
    ]


def demo_candidates() -> dict[str, list[Position]]:
    """C and D candidates keyed by candidate id."""
    return {
        "c-btc-seller": candidate_btc_seller(),
        "d-trend": candidate_trend(),
    }


def demo_history(rows: int = 600) -> tuple[np.ndarray, list[RegimeState]]:
    """Correlated BTC/ETH shocks with IV up when spot falls, labelled by regime."""
    rng = np.random.default_rng(7)
    common = rng.normal(0.0, 0.025, rows)
    eth = 0.7 * common + 0.3 * rng.normal(0.0, 0.02, rows)
    shocks = np.column_stack(
        [
            common,
            eth,
            -1.5 * common + rng.normal(0.0, 0.01, rows),
            -1.5 * eth + rng.normal(0.0, 0.01, rows),
        ]
    ).astype(np.float64)
    regimes = [RegimeState.STRESS if index % 3 == 0 else RegimeState.CALM for index in range(rows)]
    return shocks, regimes


def demo_scenarios(k: int = 3_000, seed: int = 11):
    """Bootstrap scenario set from the fixture history with regime labels."""
    shocks, regimes = demo_history()
    return bootstrap_scenarios(
        ScenarioHistory(shocks=shocks),
        k=k,
        seed=seed,
        horizon_days=2,
        regimes=regimes,
    )
