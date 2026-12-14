"""Candidate preview and ranking.

The preview is a what-if only. It never places an order and never mutates the
book. It reuses the snapshot's base scenario set and base P&L matrix, so
``es_before`` is exactly the snapshot's ES95 for the same book, seed and
scenarios, and only the candidate is repriced. Shock replay is left empty until
dated replay history lands in Phase 2.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from guardian_risk.collision import collision_report
from guardian_risk.context import (
    DEFAULT_HORIZON_DAYS,
    DEFAULT_K,
    RiskCache,
    RiskContext,
    build_context,
    scenario_signature,
)
from guardian_risk.ledger import exposure_vectors, resolve_strategy_id
from guardian_risk.models import MarketState, Position, PreviewResult
from guardian_risk.regime import RegimeState
from guardian_risk.scenarios import ScenarioHistory, ScenarioSet
from guardian_risk.tail import var_es


def preview_candidate(
    book: Iterable[Position],
    candidate: Iterable[Position],
    market: MarketState,
    scenarios: ScenarioSet | None = None,
    candidate_id: str = "",
    allocation: float = 0.0,
    confidence: float = 0.95,
    *,
    base: RiskContext | None = None,
    seed: int = 0,
    k: int = DEFAULT_K,
    horizon_days: float = DEFAULT_HORIZON_DAYS,
    history: ScenarioHistory | None = None,
    history_regimes: Sequence[RegimeState] | None = None,
    cache: RiskCache | None = None,
) -> PreviewResult:
    """Preview adding ``candidate`` to ``book`` under one scenario set.

    delta_pct = (ES_after - ES_before) / ES_before and marginal = ES_after -
    ES_before. The base P&L matrix is reused, so only the candidate is priced.
    Collisions are the pairs that involve the candidate.
    """
    if not candidate_id.strip():
        raise ValueError("candidate_id must not be blank")
    if allocation < 0:
        raise ValueError("allocation must be non-negative")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must lie strictly between 0 and 1")

    positions = list(book)
    cand = list(candidate)
    if any(resolve_strategy_id(position.strategy_id) != candidate_id for position in cand):
        raise ValueError("every candidate position must carry candidate_id as its strategy")

    if base is None:
        base = build_context(
            positions,
            market,
            seed,
            k=k,
            horizon_days=horizon_days,
            scenarios=scenarios,
            history=history,
            history_regimes=history_regimes,
            cache=cache,
        )
    else:
        if tuple(positions) != base.positions:
            raise ValueError("base context was built for a different book")
        if market != base.market:
            raise ValueError("base context was built for a different market")
        if scenarios is not None and scenario_signature(scenarios) != scenario_signature(
            base.scenarios
        ):
            raise ValueError("base context was built for different scenarios")

    es_before = var_es(base.pnl.losses(), confidence).es
    pnl_after = base.with_candidate(cand)
    es_after = var_es(pnl_after.losses(), confidence).es
    marginal = es_after - es_before
    delta_pct = marginal / es_before if es_before > 0 else 0.0

    collisions = []
    if cand:
        report = collision_report(
            pnl_after,
            base.scenarios.regimes,
            exposures=exposure_vectors(
                positions + cand, market, allocations={candidate_id: allocation}
            ),
            confidence=confidence,
        )
        collisions = [pair for pair in report.pairs if candidate_id in (pair.a, pair.b)]

    return PreviewResult(
        candidate_id=candidate_id,
        allocation=allocation,
        es_before=es_before,
        es_after=es_after,
        delta_pct=delta_pct,
        marginal=marginal,
        collisions=collisions,
        shock_replay=[],
    )


def rank_candidates(
    book: Iterable[Position],
    candidates: Mapping[str, Iterable[Position]],
    market: MarketState,
    seed: int,
    *,
    k: int = DEFAULT_K,
    horizon_days: float = DEFAULT_HORIZON_DAYS,
    confidence: float = 0.95,
    allocation: float | Mapping[str, float] = 0.0,
    scenarios: ScenarioSet | None = None,
    history: ScenarioHistory | None = None,
    history_regimes: Sequence[RegimeState] | None = None,
    cache: RiskCache | None = None,
    base: RiskContext | None = None,
) -> list[PreviewResult]:
    """Rank candidates by change in ES95, most risk-reducing first.

    The base context is built once and reused, so the common random numbers and
    P&L matrix are identical across candidates. ``rank`` is 1-based.
    """
    if not candidates:
        return []
    positions = list(book)
    if base is None:
        base = build_context(
            positions,
            market,
            seed,
            k=k,
            horizon_days=horizon_days,
            scenarios=scenarios,
            history=history,
            history_regimes=history_regimes,
            cache=cache,
        )
    results: list[PreviewResult] = []
    for candidate_id, candidate in candidates.items():
        candidate_allocation = (
            float(allocation.get(candidate_id, 0.0))
            if isinstance(allocation, Mapping)
            else allocation
        )
        results.append(
            preview_candidate(
                positions,
                candidate,
                market,
                base.scenarios,
                candidate_id,
                candidate_allocation,
                confidence,
                base=base,
            )
        )
    results.sort(key=lambda result: (result.marginal, result.candidate_id))
    return [
        result.model_copy(update={"rank": index}) for index, result in enumerate(results, start=1)
    ]


__all__ = ["preview_candidate", "rank_candidates"]
