"""Additive exposure and scenario evidence for the paper portfolio UI."""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations, product
from math import log1p

import numpy as np

from guardian_risk.ledger import FloatArray, exposure_vectors
from guardian_risk.models import MarketState, Position
from guardian_risk.regime import RegimeState
from guardian_risk.scenarios import ScenarioSet
from guardian_risk.tail import build_pnl_matrix


@dataclass(frozen=True)
class ExposurePair:
    left: str
    right: str
    overlap: float
    short_volatility: bool
    factors: dict[str, float | None]


def _cosine(a: FloatArray, b: FloatArray) -> float | None:
    norm = float(np.linalg.norm(a) * np.linalg.norm(b))
    return max(-1.0, min(1.0, float(a @ b) / norm)) if norm else None


def exposure_pairs(positions: Sequence[Position], market: MarketState) -> list[ExposurePair]:
    """Signed cosine of same-asset exposures; negative net vega flags shared short volatility."""
    pairs = []
    exposures = exposure_vectors(positions, market)
    for left, right in combinations(exposures, 2):
        a, b = left.vector(), right.vector()
        score = _cosine(a, b) or 0.0
        labels = ("delta", "gamma", "vega", "theta")
        factors = {
            factor: _cosine(a[i :: len(labels)], b[i :: len(labels)])
            for i, factor in enumerate(labels)
        }
        short_vol = all(
            sum(item.dollar_vega for item in leg.by_underlying.values()) < 0
            for leg in (left, right)
        )
        pairs.append(ExposurePair(left.strategy_id, right.strategy_id, score, short_vol, factors))
    return pairs


@dataclass(frozen=True)
class StressRow:
    label: str
    pnl_before: float
    pnl_after: float
    strategy_pnl: dict[str, float]


def stress_rows(
    positions: Sequence[Position], projected: Sequence[Position], market: MarketState
) -> list[StressRow]:
    """Reprice the current and proposed books on identical unweighted two-day shocks."""
    cases = [(spot, 0.0) for spot in (-0.2, -0.1, 0.1, 0.2)]
    cases += [(0.0, iv) for iv in (-0.1, 0.1)]
    cases += list(product((-0.2, -0.1, 0.1, 0.2), (-0.1, 0.1)))
    labels = tuple(f"Spot {spot:+.0%} · IV {iv * 100:+.0f} pts" for spot, iv in cases)
    grid = ScenarioSet(
        np.asarray([[log1p(spot), log1p(spot), iv, iv] for spot, iv in cases]),
        2.0,
        labels,
        (RegimeState.STRESS,) * len(cases),
        "paper_exposure_grid",
    )
    before = build_pnl_matrix(positions, market, grid)
    after = build_pnl_matrix(projected, market, grid)
    return [
        StressRow(
            label,
            float(base),
            float(value),
            dict(zip(after.strategy_ids, map(float, after.values[i]), strict=True)),
        )
        for i, (label, base, value) in enumerate(
            zip(labels, before.total(), after.total(), strict=True)
        )
    ]
