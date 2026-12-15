"""Intervention ladder and ES scale solver.

The ladder maps portfolio ES budget utilisation to GREEN / AMBER / RED with
hysteresis. When not GREEN it solves the largest common scale in [0, 1] for the
risk-contributing strategies that brings ES95 back under budget. MANUAL and
hedging strategies are never scaled: the result is a suggestion only and
nothing is auto-executed.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from math import isfinite

from guardian_risk.budgets import BudgetReport, StrategyBudget, build_budgets
from guardian_risk.ledger import MANUAL_STRATEGY_ID, resolve_strategy_id
from guardian_risk.models import LadderLevel, MarketState, Position
from guardian_risk.scenarios import ScenarioSet
from guardian_risk.tail import PnLMatrix, build_pnl_matrix, marginal_es, var_es

MAX_ITERATIONS = 40
BUDGET_BREACH = "budget_breach"
ALL_CONTRIBUTORS = "all_contributors"
UNIFORM = "uniform"
NO_ACTION = "none"


@dataclass(frozen=True)
class LadderPolicy:
    """Utilisation bands with asymmetric entry and exit thresholds."""

    green_exit: float = 0.70
    amber_enter: float = 0.80
    red_enter: float = 1.00
    red_exit: float = 0.90

    def __post_init__(self) -> None:
        if not 0.0 < self.green_exit < self.amber_enter < self.red_enter:
            raise ValueError("thresholds must satisfy 0 < green_exit < amber_enter < red_enter")
        if not 0.0 < self.red_exit < self.red_enter:
            raise ValueError("red_exit must lie between 0 and red_enter")


def _raw_ladder_level(
    utilization: float,
    previous: LadderLevel | None = None,
    policy: LadderPolicy | None = None,
) -> LadderLevel:
    """Classify budget utilisation, stepping one level at a time on the way down."""
    bands = policy or LadderPolicy()
    if utilization >= bands.red_enter:
        return LadderLevel.RED
    if previous is LadderLevel.RED:
        return LadderLevel.RED if utilization >= bands.red_exit else LadderLevel.AMBER
    if previous is LadderLevel.AMBER:
        return LadderLevel.AMBER if utilization >= bands.green_exit else LadderLevel.GREEN
    if utilization >= bands.amber_enter:
        return LadderLevel.AMBER
    return LadderLevel.GREEN


def ladder_level(
    utilization: float,
    previous: LadderLevel | None = None,
    policy: LadderPolicy | None = None,
    *,
    min_dwell_ticks: int = 0,
    ticks_in_level: int = 0,
) -> LadderLevel:
    """Original bands; downgrade only when age >= min_dwell_ticks; upgrades immediate."""
    if min_dwell_ticks < 0 or ticks_in_level < 0:
        raise ValueError("dwell and level age must be non-negative")
    proposed = _raw_ladder_level(utilization, previous, policy)
    order = {LadderLevel.GREEN: 0, LadderLevel.AMBER: 1, LadderLevel.RED: 2}
    if (
        previous is not None
        and order[proposed] < order[previous]
        and ticks_in_level < min_dwell_ticks
    ):
        return previous
    return proposed


@dataclass(frozen=True)
class ScaleSolution:
    """Largest common scale that keeps ES within budget."""

    scale: float
    es_before: float
    es_after: float
    budget: float
    feasible: bool
    iterations: int = 0
    simulated: bool = True


def _targets(pnl: PnLMatrix, confidence: float) -> tuple[str, ...]:
    contributions = marginal_es(pnl, confidence=confidence)
    return tuple(
        strategy_id
        for strategy_id in pnl.strategy_ids
        if strategy_id != MANUAL_STRATEGY_ID and contributions[strategy_id] > 0.0
    )


def targets_from_pnl(
    positions: Iterable[Position],
    market: MarketState,
    scenarios: ScenarioSet,
    confidence: float = 0.95,
) -> tuple[str, ...]:
    """Strategies with positive marginal ES, excluding MANUAL."""
    return _targets(build_pnl_matrix(positions, market, scenarios), confidence)


def target_strategies(pnl: PnLMatrix, confidence: float = 0.95) -> tuple[str, ...]:
    """Strategies with positive marginal ES in a PnL matrix, excluding MANUAL."""
    return _targets(pnl, confidence)


@dataclass(frozen=True)
class TargetSelection:
    """Chosen scaling targets plus the rule that selected them."""

    targets: tuple[str, ...]
    rule: str


def select_targets(
    budgets: BudgetReport,
    pnl: PnLMatrix,
    confidence: float = 0.95,
    uniform: bool = False,
) -> TargetSelection:
    """Pick scaling targets by rule.

    ``uniform`` keeps the old behaviour: every positive contributor. Otherwise
    strategies at or above 100% of their own budget are targeted, ordered by
    excess usage. MANUAL is never a target. With no breached strategy the
    selection falls back to all positive contributors.
    """
    contributors = _targets(pnl, confidence)
    if uniform:
        return TargetSelection(targets=contributors, rule=UNIFORM)
    breached = [
        budget
        for budget in budgets.strategies
        if budget.strategy_id != MANUAL_STRATEGY_ID
        and budget.strategy_id in contributors
        and budget.utilization >= 1.0
    ]
    breached.sort(key=lambda budget: (-(budget.used - budget.budget), budget.strategy_id))
    if breached:
        return TargetSelection(
            targets=tuple(budget.strategy_id for budget in breached),
            rule=BUDGET_BREACH,
        )
    return TargetSelection(targets=contributors, rule=ALL_CONTRIBUTORS)


def resolve_scale(
    positions: Iterable[Position],
    market: MarketState,
    scenarios: ScenarioSet,
    budget: float,
    selection: TargetSelection,
    confidence: float = 0.95,
    pnl: PnLMatrix | None = None,
) -> tuple[ScaleSolution, TargetSelection]:
    """Solve for the selection, escalating to all contributors if infeasible."""
    book = list(positions)
    matrix = pnl if pnl is not None else build_pnl_matrix(book, market, scenarios)
    solution = solve_scale(
        book,
        market,
        scenarios,
        budget,
        targets=selection.targets,
        confidence=confidence,
        pnl=matrix,
    )
    if solution.feasible or selection.rule in (UNIFORM, ALL_CONTRIBUTORS):
        return solution, selection
    escalated = TargetSelection(
        targets=target_strategies(matrix, confidence), rule=ALL_CONTRIBUTORS
    )
    if not escalated.targets:
        return solution, escalated
    return (
        solve_scale(
            book,
            market,
            scenarios,
            budget,
            targets=escalated.targets,
            confidence=confidence,
            pnl=matrix,
        ),
        escalated,
    )


def apply_target_scale(
    positions: Iterable[Position],
    scale: float,
    targets: Sequence[str],
) -> list[Position]:
    """Scale position sizes for target strategies only, leaving the rest intact."""
    if not 0.0 <= scale <= 1.0:
        raise ValueError("scale must lie in [0, 1]")
    target_set = {resolve_strategy_id(target) for target in targets}
    if MANUAL_STRATEGY_ID in target_set:
        raise ValueError("MANUAL must not be a scaling target")
    return [
        Position(
            strategy_id=position.strategy_id,
            instrument=position.instrument,
            size=position.size * scale
            if resolve_strategy_id(position.strategy_id) in target_set
            else position.size,
            avg_price=position.avg_price,
        )
        for position in positions
    ]


def _scaled_es(
    pnl: PnLMatrix,
    target_ids: Sequence[str],
    scale: float,
    confidence: float,
) -> float:
    """ES after scaling target columns of an existing P&L matrix.

    P&L is homogeneous in position size, so scaling a strategy's size by
    ``scale`` scales its scenario P&L column exactly.
    """
    if scale == 1.0:
        return var_es(pnl.losses(), confidence).es
    values = pnl.values.copy()
    for strategy_id in target_ids:
        values[:, pnl.strategy_ids.index(strategy_id)] *= scale
    return var_es(-values.sum(axis=1), confidence).es


def solve_scale(
    positions: Iterable[Position],
    market: MarketState,
    scenarios: ScenarioSet,
    budget: float,
    targets: Sequence[str] | None = None,
    confidence: float = 0.95,
    pnl: PnLMatrix | None = None,
) -> ScaleSolution:
    """Bisect for the largest common scale of ``targets`` with ES <= budget.

    Scaling only risk contributors is assumed monotone in the scale for
    bisection. The result is verified and, if the assumption fails, falls back
    to zeroing the targets when that is within budget.
    """
    if budget <= 0:
        raise ValueError("budget must be positive")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must lie strictly between 0 and 1")
    book = list(positions)
    matrix = pnl if pnl is not None else build_pnl_matrix(book, market, scenarios)
    if targets is None:
        targets = target_strategies(matrix, confidence)
    target_ids = tuple(targets)
    if MANUAL_STRATEGY_ID in target_ids:
        raise ValueError("MANUAL must not be a scaling target")
    if any(strategy_id not in matrix.strategy_ids for strategy_id in target_ids):
        raise ValueError("targets must be known strategies")

    es_before = var_es(matrix.losses(), confidence).es
    if es_before <= budget:
        return ScaleSolution(
            scale=1.0,
            es_before=es_before,
            es_after=es_before,
            budget=budget,
            feasible=True,
        )
    if not target_ids:
        return ScaleSolution(
            scale=0.0,
            es_before=es_before,
            es_after=es_before,
            budget=budget,
            feasible=False,
        )

    zero_es = _scaled_es(matrix, target_ids, 0.0, confidence)
    if zero_es > budget:
        return ScaleSolution(
            scale=0.0,
            es_before=es_before,
            es_after=zero_es,
            budget=budget,
            feasible=False,
        )

    low, high = 0.0, 1.0
    iterations = 0
    for _ in range(MAX_ITERATIONS):
        iterations += 1
        mid = 0.5 * (low + high)
        mid_es = _scaled_es(matrix, target_ids, mid, confidence)
        if mid_es <= budget:
            low = mid
        else:
            high = mid

    es_after = _scaled_es(matrix, target_ids, low, confidence)
    if es_after > budget + 1e-6:
        low = 0.0
        es_after = zero_es
    return ScaleSolution(
        scale=low,
        es_before=es_before,
        es_after=es_after,
        budget=budget,
        feasible=es_after <= budget + 1e-6,
        iterations=iterations,
    )


@dataclass(frozen=True)
class LadderDecision:
    """Suggested ladder action; never executed automatically."""

    level: LadderLevel
    utilization: float
    budget: float
    es_before: float
    es_after: float
    scale: float
    targets: tuple[str, ...]
    rule: str
    usage: tuple[StrategyBudget, ...]
    feasible: bool
    reason: str
    coverage_valid: bool = True
    manual_breach: bool = False
    manual_reason: str = ""
    iterations: int = 0
    simulated: bool = True


def _manual_suggestion(budgets: BudgetReport) -> tuple[bool, str]:
    """Separate, suggest-only note when MANUAL exceeds its own budget."""
    manual = next(
        (budget for budget in budgets.strategies if budget.strategy_id == MANUAL_STRATEGY_ID),
        None,
    )
    if manual is None or not manual.breached:
        return False, ""
    if manual.budget <= 0:
        return True, (
            f"MANUAL has no allocated budget and used {manual.used:,.0f}; "
            "manual review suggested, never auto-reduced"
        )
    utilization = manual.utilization
    utilization_text = f"{utilization:.0%}" if isfinite(utilization) else "unbounded"
    return True, (
        f"MANUAL uses {utilization_text} of its own budget "
        f"({manual.used:,.0f} of {manual.budget:,.0f}); manual review suggested, "
        "never auto-reduced"
    )


def _ladder_decision(
    positions: Iterable[Position],
    market: MarketState,
    scenarios: ScenarioSet,
    total_budget: float,
    allocations: dict[str, float] | None = None,
    previous: LadderLevel | None = None,
    policy: LadderPolicy | None = None,
    confidence: float = 0.95,
    uniform: bool = False,
    pnl: PnLMatrix | None = None,
    min_dwell_ticks: int = 0,
    ticks_in_level: int = 0,
) -> LadderDecision:
    """Assess utilisation and, if not GREEN, solve a suggested scale-down.

    Targets are strategies at or above 100% of their own budget, ordered by
    excess. If that is infeasible the ladder escalates to all positive
    contributors. ``uniform=True`` restores the earlier all-contributors rule.
    MANUAL is never targeted.
    """
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must lie strictly between 0 and 1")
    book = list(positions)
    matrix = pnl if pnl is not None else build_pnl_matrix(book, market, scenarios)
    budgets = build_budgets(matrix, allocations, total_budget, confidence)
    utilization = budgets.utilization
    level = ladder_level(
        utilization,
        previous,
        policy,
        min_dwell_ticks=min_dwell_ticks,
        ticks_in_level=ticks_in_level,
    )
    es_before = budgets.total_used

    if level is LadderLevel.GREEN:
        manual_breach, manual_reason = _manual_suggestion(budgets)
        return LadderDecision(
            level=level,
            utilization=utilization,
            budget=total_budget,
            es_before=es_before,
            es_after=es_before,
            scale=1.0,
            targets=(),
            rule=NO_ACTION,
            usage=budgets.strategies,
            feasible=True,
            reason=f"ES95 uses {utilization:.0%} of budget; no action suggested",
            manual_breach=manual_breach,
            manual_reason=manual_reason,
        )

    selection = select_targets(budgets, matrix, confidence, uniform)
    solution, selected = resolve_scale(
        book, market, scenarios, total_budget, selection, confidence, pnl=matrix
    )
    manual_breach, manual_reason = _manual_suggestion(budgets)
    reason = (
        f"ES95 uses {utilization:.0%} of budget; rule {selected.rule}; suggest scaling "
        f"{', '.join(selected.targets) if selected.targets else 'no strategy'} "
        f"to {solution.scale:.2f} for ES95 {solution.es_after:,.0f}"
    )
    return LadderDecision(
        level=level,
        utilization=utilization,
        budget=total_budget,
        es_before=es_before,
        es_after=solution.es_after,
        scale=solution.scale,
        targets=selected.targets,
        rule=selected.rule,
        usage=budgets.strategies,
        feasible=solution.feasible,
        reason=reason,
        manual_breach=manual_breach,
        manual_reason=manual_reason,
        iterations=solution.iterations,
    )


__all__ = [
    "ALL_CONTRIBUTORS",
    "BUDGET_BREACH",
    "NO_ACTION",
    "UNIFORM",
    "LadderDecision",
    "LadderPolicy",
    "ScaleSolution",
    "TargetSelection",
    "apply_target_scale",
    "ladder_decision",
    "ladder_level",
    "resolve_scale",
    "select_targets",
    "solve_scale",
    "target_strategies",
    "targets_from_pnl",
]


def ladder_decision(
    positions: Iterable[Position],
    market: MarketState,
    scenarios: ScenarioSet,
    total_budget: float,
    allocations: dict[str, float] | None = None,
    previous: LadderLevel | None = None,
    policy: LadderPolicy | None = None,
    confidence: float = 0.95,
    uniform: bool = False,
    pnl: PnLMatrix | None = None,
    min_dwell_ticks: int = 0,
    ticks_in_level: int = 0,
) -> LadderDecision:
    """Original decision plus additive coverage metadata; ES and actions unchanged."""
    from guardian_risk.coverage import scenario_coverage

    decision = _ladder_decision(
        positions,
        market,
        scenarios,
        total_budget,
        allocations,
        previous,
        policy,
        confidence,
        uniform,
        pnl,
        min_dwell_ticks,
        ticks_in_level,
    )
    coverage = scenario_coverage(scenarios)
    return replace(
        decision,
        coverage_valid=coverage.valid,
        reason=decision.reason
        if coverage.valid
        else f"{decision.reason}; insufficient stress coverage",
    )
