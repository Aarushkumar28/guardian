"""Position ledger, MANUAL attribution and exposure vectors.

Unattributed fills and positions are assigned to the reserved ``MANUAL``
strategy. MANUAL is a first-class book member but is never auto-reduced by the
controller. All functions are pure and deterministic.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from guardian_risk.bs import bs_greeks
from guardian_risk.models import (
    Fill,
    Instrument,
    InstrumentKind,
    MarketState,
    Position,
    Side,
)

MANUAL_STRATEGY_ID = "MANUAL"
Mode = Literal["replay", "testnet", "live"]
FloatArray = NDArray[np.float64]
EPSILON = 1e-12


def resolve_strategy_id(strategy_id: str | None) -> str:
    """Return the strategy attribution, mapping missing or blank values to MANUAL."""
    if strategy_id is None or not strategy_id.strip():
        return MANUAL_STRATEGY_ID
    return strategy_id.strip()


@dataclass
class _Aggregate:
    instrument: Instrument
    strategy_id: str
    size: float
    avg_price: float


def positions_from_fills(fills: Iterable[Fill]) -> list[Position]:
    """Net signed positions from fills.

    size = sum(buy size) - sum(sell size), per (strategy, instrument).
    average price is size-weighted while adding, unchanged while reducing, and
    reset to the fill price when a position flips sign.
    """
    aggregates: dict[tuple[str, str], _Aggregate] = {}
    for fill in fills:
        strategy_id = resolve_strategy_id(fill.strategy_id)
        key = (strategy_id, fill.instrument.symbol)
        signed = fill.size if fill.side is Side.BUY else -fill.size
        existing = aggregates.get(key)
        if existing is None:
            aggregates[key] = _Aggregate(
                instrument=fill.instrument,
                strategy_id=strategy_id,
                size=signed,
                avg_price=fill.price,
            )
            continue

        old_size = existing.size
        new_size = old_size + signed
        if abs(new_size) <= EPSILON:
            del aggregates[key]
            continue
        if abs(old_size) <= EPSILON or old_size * signed > 0:
            existing.avg_price = (
                abs(old_size) * existing.avg_price + abs(signed) * fill.price
            ) / abs(new_size)
        elif old_size * new_size < 0:
            existing.avg_price = fill.price
        existing.size = new_size

    return [
        Position(
            strategy_id=aggregate.strategy_id,
            instrument=aggregate.instrument,
            size=aggregate.size,
            avg_price=aggregate.avg_price,
        )
        for _, aggregate in sorted(aggregates.items())
    ]


def net_by_symbol(positions: Iterable[Position]) -> dict[str, float]:
    """Net signed size per instrument symbol, ignoring strategy attribution."""
    totals: dict[str, float] = {}
    for position in positions:
        symbol = position.instrument.symbol
        totals[symbol] = totals.get(symbol, 0.0) + position.size
    return {symbol: total for symbol, total in totals.items() if abs(total) > EPSILON}


def derive_manual_positions(
    account_positions: Iterable[Position],
    attributed_positions: Iterable[Position],
    mode: Mode,
) -> list[Position]:
    """Derive MANUAL in live/testnet as account net minus attributed net.

    In replay mode there is no account feed, so the result is empty. MANUAL
    positions already supplied by the caller are excluded from the attributed
    total to avoid double counting.
    """
    if mode not in ("replay", "testnet", "live"):
        raise ValueError(f"mode must be replay, testnet or live, got {mode!r}")
    if mode == "replay":
        return []

    account = list(account_positions)
    attributed = [
        position
        for position in attributed_positions
        if resolve_strategy_id(position.strategy_id) != MANUAL_STRATEGY_ID
    ]
    account_net = net_by_symbol(account)
    attributed_net = net_by_symbol(attributed)
    account_instruments: dict[str, Instrument] = {
        position.instrument.symbol: position.instrument for position in account
    }
    attributed_instruments: dict[str, Instrument] = {
        position.instrument.symbol: position.instrument for position in attributed
    }
    average_prices: dict[str, float] = {}
    for position in account:
        average_prices.setdefault(position.instrument.symbol, position.avg_price)

    manual: list[Position] = []
    for symbol in sorted(set(account_net) | set(attributed_net)):
        size = account_net.get(symbol, 0.0) - attributed_net.get(symbol, 0.0)
        if abs(size) <= EPSILON:
            continue
        instrument = account_instruments.get(symbol) or attributed_instruments[symbol]
        manual.append(
            Position(
                strategy_id=MANUAL_STRATEGY_ID,
                instrument=instrument,
                size=size,
                avg_price=average_prices.get(symbol, 0.0),
            )
        )
    return manual


@dataclass(frozen=True)
class UnderlyingExposure:
    """Dollar exposures for one strategy in one underlying.

    dollar_delta = delta * spot * multiplier * size
    dollar_gamma = gamma * spot^2 * multiplier * size * 0.01  (per 1% move)
    dollar_vega  = vega * multiplier * size * 0.01            (per vol point)
    theta        = theta_year * multiplier * size / 365       (per day)
    """

    underlying: str
    dollar_delta: float
    dollar_gamma: float
    dollar_vega: float
    theta: float

    def vector(self) -> FloatArray:
        return np.array(
            [self.dollar_delta, self.dollar_gamma, self.dollar_vega, self.theta],
            dtype=np.float64,
        )


@dataclass(frozen=True)
class StrategyExposure:
    """Exposure vectors for a strategy, normalised by its allocation."""

    strategy_id: str
    allocation: float
    by_underlying: Mapping[str, UnderlyingExposure]

    def vector(self) -> FloatArray:
        """Concatenate normalised [delta, gamma, vega, theta] per underlying.

        Underlyings are ordered as supplied by ``exposure_vectors`` (BTC, ETH by
        default). A non-positive allocation produces a zero vector because there
        is no capital to normalise against.
        """
        raw = np.concatenate([exposure.vector() for exposure in self.by_underlying.values()])
        if self.allocation <= 0:
            return np.zeros_like(raw)
        return raw / self.allocation


def exposure_vectors(
    positions: Iterable[Position],
    market: MarketState,
    allocations: Mapping[str, float] | None = None,
    valuation_ts: datetime | None = None,
    underlyings: Sequence[str] = ("BTC", "ETH"),
) -> list[StrategyExposure]:
    """Build per-strategy exposure vectors from positions and a market state.

    Options are repriced with Black-Scholes greeks at ``valuation_ts`` (default
    ``market.ts``). Perps are linear. Each strategy vector is concatenated in
    ``underlyings`` order and divided by its allocation.
    """
    ts = valuation_ts or market.ts
    allocation_map = allocations or {}
    grouped: dict[str, dict[str, UnderlyingExposure]] = {}
    for position in positions:
        strategy_id = resolve_strategy_id(position.strategy_id)
        instrument = position.instrument
        underlying = instrument.underlying
        if underlying not in market.spot or underlying not in market.atm_iv:
            raise ValueError(f"market state is missing underlying {underlying!r}")
        if underlying not in underlyings:
            raise ValueError(f"underlying {underlying!r} is not in the exposure universe")

        spot = market.spot[underlying]
        size = position.size
        multiplier = instrument.multiplier
        if instrument.kind is InstrumentKind.PERP:
            dollar_delta = spot * multiplier * size
            dollar_gamma = 0.0
            dollar_vega = 0.0
            theta = 0.0
        elif instrument.kind is InstrumentKind.PROXY:
            params = instrument.proxy
            if params is None:
                raise ValueError("proxy instrument requires proxy parameters")
            # The proxy P&L is quoted in relative returns, so dollar delta is
            # spot_beta * multiplier * size with no spot factor. Gamma is the
            # change in dollar delta per 1% relative move.
            dollar_delta = params.spot_beta * multiplier * size
            dollar_gamma = params.abs_spot_beta * multiplier * size * 0.01
            dollar_vega = params.iv_beta * multiplier * size * 0.01
            theta = 0.0
        else:
            if instrument.strike is None or instrument.expiry is None:
                raise ValueError("option instrument requires strike and expiry")
            tau = max((instrument.expiry - ts).total_seconds() / (365.0 * 86_400.0), 0.0)
            greeks = bs_greeks(
                spot,
                instrument.strike,
                tau,
                market.atm_iv[underlying],
                market.rate,
                kind=instrument.kind.value,
            )
            delta = float(greeks.delta)
            gamma = float(greeks.gamma)
            vega = float(greeks.vega)
            theta_year = float(greeks.theta)
            dollar_delta = delta * spot * multiplier * size
            dollar_gamma = gamma * spot**2 * multiplier * size * 0.01
            dollar_vega = vega * multiplier * size * 0.01
            theta = theta_year * multiplier * size / 365.0

        bucket = grouped.setdefault(
            strategy_id,
            {name: UnderlyingExposure(name, 0.0, 0.0, 0.0, 0.0) for name in underlyings},
        )
        previous = bucket[underlying]
        bucket[underlying] = UnderlyingExposure(
            underlying=underlying,
            dollar_delta=previous.dollar_delta + dollar_delta,
            dollar_gamma=previous.dollar_gamma + dollar_gamma,
            dollar_vega=previous.dollar_vega + dollar_vega,
            theta=previous.theta + theta,
        )

    return [
        StrategyExposure(
            strategy_id=strategy_id,
            allocation=float(allocation_map.get(strategy_id, 1.0)),
            by_underlying=bucket,
        )
        for strategy_id, bucket in sorted(grouped.items())
    ]


__all__ = [
    "MANUAL_STRATEGY_ID",
    "StrategyExposure",
    "UnderlyingExposure",
    "derive_manual_positions",
    "exposure_vectors",
    "net_by_symbol",
    "positions_from_fills",
    "resolve_strategy_id",
]
