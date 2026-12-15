"""End-to-end risk snapshot: one deterministic call over a book and market.

``risk.snapshot(book, market, seed)`` builds seeded scenarios, reprices the
book, and returns tail risk, marginal attribution, budgets, regime-conditional
collisions and the ladder suggestion. Everything is computed; nothing is
auto-executed.

The snapshot and preview share a ``RiskContext`` (scenario set plus base P&L),
so preview ES before is exactly the snapshot ES95 for the same inputs.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from guardian_risk.budgets import BudgetReport, StrategyBudget, build_budgets
from guardian_risk.collision import collision_report
from guardian_risk.confidence import assess_confidence
from guardian_risk.context import (
    DEFAULT_HORIZON_DAYS,
    DEFAULT_K,
    RiskCache,
    RiskContext,
    build_context,
)
from guardian_risk.coverage import scenario_coverage
from guardian_risk.ladder import LadderDecision, LadderPolicy, ladder_decision
from guardian_risk.ledger import exposure_vectors
from guardian_risk.models import (
    CollisionReport,
    LadderLevel,
    MarketState,
    Position,
    RiskReport,
)
from guardian_risk.regime import RegimeState
from guardian_risk.scenarios import ScenarioHistory, ScenarioSet
from guardian_risk.tail import bootstrap_ci, marginal_es, var_es

DEFAULT_BUDGET_FRACTION = 0.9
CI_RESAMPLES = 1_000


@dataclass(frozen=True)
class RiskSnapshot:
    """Complete risk picture for one book at one point in time."""

    report: RiskReport
    collision: CollisionReport
    ladder: LadderDecision
    usage: tuple[StrategyBudget, ...]
    tail_size: int
    ci_width: float
    budget: float
    strategy_ids: tuple[str, ...]
    n_scenarios: int
    horizon_days: float
    seed: int
    context: RiskContext
    simulated: bool = True


def _shares(contributions: dict[str, float]) -> dict[str, float]:
    positive = sum(max(value, 0.0) for value in contributions.values())
    if positive <= 0:
        return {strategy_id: 0.0 for strategy_id in contributions}
    return {strategy_id: max(value, 0.0) / positive for strategy_id, value in contributions.items()}


def snapshot(
    book: Iterable[Position],
    market: MarketState,
    seed: int,
    *,
    k: int = DEFAULT_K,
    horizon_days: float = DEFAULT_HORIZON_DAYS,
    confidence: float = 0.95,
    scenarios: ScenarioSet | None = None,
    history: ScenarioHistory | None = None,
    history_regimes: Sequence[RegimeState] | None = None,
    total_budget: float | None = None,
    allocations: dict[str, float] | None = None,
    previous_ladder: LadderLevel | None = None,
    policy: LadderPolicy | None = None,
    cache: RiskCache | None = None,
    min_dwell_ticks: int = 0,
    ticks_in_level: int = 0,
) -> RiskSnapshot:
    """Compute the full risk snapshot for ``book`` under ``market``.

    Scenarios are the supplied set, or a seeded bootstrap of ``history``, or a
    seeded synthetic history when neither is given. With no explicit budget
    the snapshot uses 90% of the computed ES95 as a demo limit. A supplied
    ``cache`` reuses the base P&L matrix across repeated calls.
    """
    if seed < 0:
        raise ValueError("seed must be non-negative")
    if k <= 0:
        raise ValueError("k must be positive")
    if horizon_days <= 0:
        raise ValueError("horizon_days must be positive")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must lie strictly between 0 and 1")

    positions = list(book)
    context = build_context(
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
    pnl = context.pnl
    scenario_set = context.scenarios
    es = var_es(pnl.losses(), confidence)
    interval = bootstrap_ci(pnl.losses(), confidence=confidence, n_boot=CI_RESAMPLES, seed=seed + 7)
    assessment = assess_confidence(interval)
    contributions = marginal_es(pnl, confidence)

    budget = total_budget if total_budget is not None else es.es * DEFAULT_BUDGET_FRACTION
    if budget <= 0:
        budget = 1.0
    budgets: BudgetReport = build_budgets(pnl, allocations, budget, confidence)
    ladder = ladder_decision(
        positions,
        market,
        scenario_set,
        total_budget=budget,
        allocations=allocations,
        previous=previous_ladder,
        policy=policy,
        confidence=confidence,
        pnl=pnl,
        min_dwell_ticks=min_dwell_ticks,
        ticks_in_level=ticks_in_level,
    )
    exposures = exposure_vectors(positions, market, allocations=allocations)
    collisions = collision_report(pnl, scenario_set.regimes, exposures=exposures)

    coverage = scenario_coverage(scenario_set)
    report = RiskReport(
        coverage_valid=coverage.valid,
        coverage_note=coverage.note,
        es95=es.es,
        var95=es.var,
        contributions=contributions,
        shares=_shares(contributions),
        ci_low=interval.lower,
        ci_high=interval.upper,
        confidence=assessment.level,
    )
    return RiskSnapshot(
        report=report,
        collision=collisions,
        ladder=ladder,
        usage=budgets.strategies,
        tail_size=es.tail_size,
        ci_width=interval.upper - interval.lower,
        budget=budget,
        strategy_ids=pnl.strategy_ids,
        n_scenarios=len(scenario_set),
        horizon_days=scenario_set.horizon_days,
        seed=seed,
        context=context,
    )


__all__ = ["RiskSnapshot", "snapshot"]
