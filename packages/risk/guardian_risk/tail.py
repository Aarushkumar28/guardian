"""Scenario P&L, tail risk and bootstrap confidence intervals.

Losses are ``-(scenario P&L)``. VaR95 is the smallest loss in the worst 5% of
scenarios and ES95 is the mean of those worst losses; both are floored at zero
because a profitable tail is not a risk charge. Marginal ES is the
Euler-style conditional mean of each strategy's loss over the tail scenarios,
so the contributions sum to the unfloored ES.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from guardian_risk.bs import bs_price
from guardian_risk.ledger import resolve_strategy_id
from guardian_risk.models import InstrumentKind, MarketState, Position
from guardian_risk.scenarios import ScenarioSet

FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class PnLMatrix:
    """K x S scenario P&L, one column per strategy including MANUAL."""

    values: FloatArray
    strategy_ids: tuple[str, ...]
    scenario_labels: tuple[str, ...]
    horizon_days: float
    simulated: bool = True

    def __post_init__(self) -> None:
        if self.values.ndim != 2:
            raise ValueError("pnl values must be two-dimensional")
        if self.values.shape[1] != len(self.strategy_ids):
            raise ValueError("strategy_ids must match the number of pnl columns")
        if self.values.shape[0] != len(self.scenario_labels):
            raise ValueError("scenario_labels must match the number of pnl rows")

    def total(self) -> FloatArray:
        """Portfolio P&L per scenario: the row sum across strategies."""
        return self.values.sum(axis=1)

    def losses(self) -> FloatArray:
        """Loss per scenario, the negation of total P&L."""
        return -self.total()


def _column(pnl: PnLMatrix, strategy_id: str) -> FloatArray:
    return pnl.values[:, pnl.strategy_ids.index(strategy_id)]


def _option_value(
    spot: float | FloatArray,
    strike: float,
    tau: float,
    sigma: float | FloatArray,
    rate: float,
    kind: str,
) -> FloatArray:
    return bs_price(spot, strike, max(tau, 0.0), sigma, rate, kind=kind)


def _spot_paths(market: MarketState, shocks: FloatArray) -> dict[str, FloatArray]:
    """Multiplicative spot paths, ``S' = S exp(dlogS)``."""
    return {
        "BTC": market.spot["BTC"] * np.exp(shocks[:, 0]),
        "ETH": market.spot["ETH"] * np.exp(shocks[:, 1]),
    }


def _iv_paths(market: MarketState, shocks: FloatArray) -> dict[str, FloatArray]:
    """Additive IV paths clipped at zero."""
    return {
        "BTC": np.maximum(market.atm_iv["BTC"] + shocks[:, 2], 0.0),
        "ETH": np.maximum(market.atm_iv["ETH"] + shocks[:, 3], 0.0),
    }


def _position_pnl(
    position: Position,
    market: MarketState,
    horizon_years: float,
    spot: dict[str, FloatArray],
    iv: dict[str, FloatArray],
) -> FloatArray:
    """P&L for one position across every scenario, as a vector."""
    instrument = position.instrument
    underlying = instrument.underlying
    old_spot = market.spot[underlying]
    multiplier = instrument.multiplier
    size = position.size

    if instrument.kind is InstrumentKind.PERP:
        return (spot[underlying] - old_spot) * multiplier * size

    if instrument.kind is InstrumentKind.PROXY:
        params = instrument.proxy
        if params is None:
            raise ValueError("proxy instrument requires proxy parameters")
        relative = spot[underlying] / old_spot - 1.0
        change_iv = iv[underlying] - market.atm_iv[underlying]
        return (
            (
                params.spot_beta * relative
                + params.abs_spot_beta * np.abs(relative)
                + params.iv_beta * change_iv
            )
            * multiplier
            * size
        )

    if instrument.strike is None or instrument.expiry is None:
        raise ValueError("option instrument requires strike and expiry")
    strike = instrument.strike
    tau = (instrument.expiry - market.ts).total_seconds() / (365.0 * 86_400.0)
    old_tau = max(tau, 0.0)
    new_tau = max(tau - horizon_years, 0.0)
    kind = instrument.kind.value
    old_value = float(
        _option_value(old_spot, strike, old_tau, market.atm_iv[underlying], market.rate, kind)
    )
    new_values = _option_value(spot[underlying], strike, new_tau, iv[underlying], market.rate, kind)
    return (new_values - old_value) * multiplier * size


def build_pnl_matrix(
    positions: Iterable[Position],
    market: MarketState,
    scenarios: ScenarioSet,
) -> PnLMatrix:
    """Full-reprice P&L for every position under every scenario shock.

    Spot shocks are multiplicative: ``S' = S exp(dlogS)``. IV shocks are
    additive in volatility units and clipped at zero. Options are revalued at
    the horizon, so time decay is included. Pricing is vectorised across
    scenarios: one Black-Scholes call per position, not one per scenario.
    """
    book = list(positions)
    strategy_ids = tuple(sorted({resolve_strategy_id(position.strategy_id) for position in book}))
    column_of = {strategy_id: index for index, strategy_id in enumerate(strategy_ids)}
    horizon_years = scenarios.horizon_days / 365.0
    values = np.zeros((len(scenarios), len(strategy_ids)), dtype=np.float64)
    shocks = np.asarray(scenarios.shocks, dtype=np.float64)
    spot = _spot_paths(market, shocks)
    iv = _iv_paths(market, shocks)

    for position in book:
        strategy_id = resolve_strategy_id(position.strategy_id)
        values[:, column_of[strategy_id]] += _position_pnl(
            position, market, horizon_years, spot, iv
        )

    return PnLMatrix(
        values=values,
        strategy_ids=strategy_ids,
        scenario_labels=scenarios.labels,
        horizon_days=scenarios.horizon_days,
    )


@dataclass(frozen=True)
class VarEs:
    """Empirical tail risk in currency units."""

    var: float
    es: float
    tail_size: int
    n_scenarios: int


def _tail_size(n: int, confidence: float) -> int:
    return max(1, int(np.ceil(round((1.0 - confidence) * n, 9))))


def var_es(losses: FloatArray, confidence: float = 0.95) -> VarEs:
    """Empirical VaR and ES of losses.

    k = max(1, ceil((1 - confidence) n)); VaR = k-th largest loss;
    ES = mean of the k largest losses; both floored at zero.
    """
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must lie strictly between 0 and 1")
    values = np.asarray(losses, dtype=np.float64)
    if values.size == 0:
        raise ValueError("losses must not be empty")
    if np.any(~np.isfinite(values)):
        raise ValueError("losses must be finite")
    n = int(values.size)
    k = _tail_size(n, confidence)
    worst = np.sort(values)[::-1][:k]
    return VarEs(
        var=float(max(worst[-1], 0.0)),
        es=float(max(worst.mean(), 0.0)),
        tail_size=k,
        n_scenarios=n,
    )


def marginal_es(pnl: PnLMatrix, confidence: float = 0.95) -> dict[str, float]:
    """Euler-style ES contribution of each strategy.

    The tail set is the k worst total-loss scenarios. Each strategy's marginal
    ES is its mean loss over that set, so the contributions sum to the
    unfloored ES. Hedges that gain in the tail contribute negatively.
    """
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must lie strictly between 0 and 1")
    losses = pnl.losses()
    k = _tail_size(losses.size, confidence)
    tail = np.argsort(losses)[::-1][:k]
    return {
        strategy_id: float(np.mean(-_column(pnl, strategy_id)[tail]))
        for strategy_id in pnl.strategy_ids
    }


@dataclass(frozen=True)
class ConfidenceInterval:
    """Bootstrap confidence interval for an ES estimate."""

    point: float
    lower: float
    upper: float
    n_boot: int
    tail_size: int = 0


def bootstrap_ci(
    losses: FloatArray,
    confidence: float = 0.95,
    n_boot: int = 1000,
    seed: int = 0,
    level: float = 0.95,
) -> ConfidenceInterval:
    """Seeded bootstrap interval for ES by resampling scenarios with replacement."""
    if n_boot <= 0:
        raise ValueError("n_boot must be positive")
    if seed < 0:
        raise ValueError("seed must be non-negative")
    if not 0.0 < level < 1.0:
        raise ValueError("level must lie strictly between 0 and 1")
    values = np.asarray(losses, dtype=np.float64)
    if values.size == 0:
        raise ValueError("losses must not be empty")
    point = var_es(values, confidence).es
    k = _tail_size(int(values.size), confidence)
    rng = np.random.default_rng(seed)
    estimates = np.empty(n_boot, dtype=np.float64)
    chunk = 256
    for start in range(0, n_boot, chunk):
        stop = min(start + chunk, n_boot)
        samples = rng.choice(values, size=(stop - start, values.size), replace=True)
        tail = np.partition(samples, values.size - k, axis=1)[:, values.size - k :]
        estimates[start:stop] = tail.mean(axis=1)
    alpha = (1.0 - level) / 2.0
    lower, upper = np.quantile(estimates, [alpha, 1.0 - alpha])
    return ConfidenceInterval(
        point=point,
        lower=float(lower),
        upper=float(upper),
        n_boot=n_boot,
        tail_size=k,
    )


def scale_positions(positions: Iterable[Position], factor: float) -> list[Position]:
    """Scale every position size by a non-negative factor, keeping prices."""
    if factor < 0:
        raise ValueError("factor must be non-negative")
    return [
        Position(
            strategy_id=position.strategy_id,
            instrument=position.instrument,
            size=position.size * factor,
            avg_price=position.avg_price,
        )
        for position in positions
    ]


__all__ = [
    "ConfidenceInterval",
    "PnLMatrix",
    "VarEs",
    "bootstrap_ci",
    "build_pnl_matrix",
    "marginal_es",
    "scale_positions",
    "var_es",
]
