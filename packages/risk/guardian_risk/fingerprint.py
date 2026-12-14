"""Rules-only strategy fingerprint.

Clustering is deliberately deferred: this module maps deterministic exposure
signs to archetype probabilities and quotes the rules that fired. It never
guesses from a model and never uses random state. A strategy's fingerprint is
derived from its own positions, so it is stable for a given book and market.

Scores count evidence instead of normalising unlike greek units against one
scale:
- short vega + short gamma -> SHORT_VOL
- long vega + long gamma -> LONG_VOL
- |net delta| dominant over the other greeks -> DIRECTIONAL
- positive theta with little gamma and vega -> CARRY
- gross exposure far above allocation -> LIQUIDITY_HUNGRY
- MEAN_REVERSION keeps a small prior until path history exists
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import numpy as np

from guardian_risk.ledger import exposure_vectors, resolve_strategy_id
from guardian_risk.models import Archetype, Fingerprint, MarketState, Position

PRIOR = 0.02
TOP_FACTORS = 4


def _gross_notional(positions: Iterable[Position], market: MarketState) -> float:
    total = 0.0
    for position in positions:
        underlying = position.instrument.underlying
        spot = market.spot.get(underlying, 0.0)
        total += spot * position.instrument.multiplier * abs(position.size)
    return total


def _softmax(scores: Mapping[Archetype, float]) -> dict[Archetype, float]:
    keys = list(scores)
    raw = np.array([scores[key] for key in keys], dtype=np.float64)
    shifted = np.exp(raw - float(np.max(raw)))
    total = float(shifted.sum())
    return {key: float(value / total) for key, value in zip(keys, shifted, strict=True)}


def strategy_fingerprint(
    strategy_id: str,
    positions: Iterable[Position],
    market: MarketState,
    allocations: Mapping[str, float] | None = None,
) -> Fingerprint:
    """Fingerprint one strategy from its positions and market state."""
    if not strategy_id.strip():
        raise ValueError("strategy_id must not be blank")
    book = [
        position
        for position in positions
        if resolve_strategy_id(position.strategy_id) == strategy_id
    ]
    if not book:
        raise ValueError(f"no positions found for strategy {strategy_id!r}")

    allocation = float((allocations or {}).get(strategy_id, 1.0))
    exposure = exposure_vectors(book, market, allocations={strategy_id: allocation})[0]
    delta = sum(bucket.dollar_delta for bucket in exposure.by_underlying.values())
    gamma = sum(bucket.dollar_gamma for bucket in exposure.by_underlying.values())
    vega = sum(bucket.dollar_vega for bucket in exposure.by_underlying.values())
    theta = sum(bucket.theta for bucket in exposure.by_underlying.values())

    gross = _gross_notional(book, market)
    leverage = gross / allocation if allocation > 0 else 0.0
    liquidity = min(max(leverage - 1.0, 0.0) / 9.0, 1.0)

    short_evidence = 2.0 * (vega < 0) + 2.0 * (gamma < 0) + 0.5 * (theta > 0)
    long_evidence = 2.0 * (vega > 0) + 2.0 * (gamma > 0)
    directional_evidence = (
        2.0 if delta != 0.0 and abs(delta) >= 0.5 * (abs(gamma) + abs(vega) + abs(theta)) else 0.0
    )
    carry_evidence = (
        2.0 if theta > 0 and abs(gamma) <= abs(theta) and abs(vega) <= abs(theta) else 0.0
    )
    scores = {
        Archetype.SHORT_VOL: short_evidence + PRIOR,
        Archetype.LONG_VOL: long_evidence + PRIOR,
        Archetype.DIRECTIONAL: directional_evidence + PRIOR,
        Archetype.CARRY: carry_evidence + PRIOR,
        Archetype.MEAN_REVERSION: PRIOR,
        Archetype.LIQUIDITY_HUNGRY: 0.8 * liquidity + PRIOR,
    }
    probs = _softmax(scores)
    ranked = sorted(probs.items(), key=lambda item: (-item[1], item[0].value))
    top, second = ranked[0][1], ranked[1][1]
    confidence = float(np.clip(0.5 + 0.5 * (top - second), 0.0, 1.0))

    factors: list[str] = []
    if vega < 0:
        factors.append(f"short vega {vega:,.0f}")
    elif vega > 0:
        factors.append(f"long vega {vega:,.0f}")
    if gamma < 0:
        factors.append(f"short gamma {gamma:,.0f}")
    elif gamma > 0:
        factors.append(f"long gamma {gamma:,.0f}")
    if directional_evidence > 0:
        factors.append(f"net delta {delta:,.0f}")
    if theta > 0:
        factors.append(f"positive theta {theta:,.2f}/day")
    if leverage > 1.0:
        factors.append(f"gross leverage {leverage:.1f}x")

    if not factors:
        uniform = {archetype: 1.0 / len(Archetype) for archetype in Archetype}
        return Fingerprint(
            strategy_id=strategy_id,
            probs=uniform,
            confidence=0.0,
            top_factors=["flat exposure: no archetype evidence"],
        )

    return Fingerprint(
        strategy_id=strategy_id,
        probs=probs,
        confidence=confidence,
        top_factors=factors[:TOP_FACTORS],
    )


def fingerprint_book(
    book: Iterable[Position],
    market: MarketState,
    allocations: Mapping[str, float] | None = None,
) -> dict[str, Fingerprint]:
    """Fingerprint every strategy in the book, including MANUAL."""
    positions = list(book)
    strategy_ids = sorted({resolve_strategy_id(position.strategy_id) for position in positions})
    return {
        strategy_id: strategy_fingerprint(strategy_id, positions, market, allocations)
        for strategy_id in strategy_ids
    }


__all__ = ["fingerprint_book", "strategy_fingerprint"]
