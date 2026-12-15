"""ES budget allocation and utilisation.

The portfolio ES95 budget is split across strategies in proportion to allocated
capital. Each strategy's usage is its positive marginal ES, rescaled so the
positive usages sum to portfolio ES95. Strategies with a negative contribution
(hedges) use no budget.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from guardian_risk.tail import PnLMatrix, marginal_es, var_es


@dataclass(frozen=True)
class StrategyBudget:
    """Budget and usage for one strategy, in currency units."""

    strategy_id: str
    budget: float
    used: float

    @property
    def utilization(self) -> float:
        """Used / budget; infinite when there is usage and no budget."""
        if self.budget > 0:
            return self.used / self.budget
        return 0.0 if self.used == 0.0 else float("inf")

    @property
    def breached(self) -> bool:
        """True when usage exceeds budget."""
        return self.used > self.budget


@dataclass(frozen=True)
class BudgetReport:
    """Portfolio budget, utilisation and per-strategy budgets."""

    total_budget: float
    total_used: float
    strategies: tuple[StrategyBudget, ...]
    simulated: bool = True

    @property
    def utilization(self) -> float:
        if self.total_budget > 0:
            return self.total_used / self.total_budget
        return 0.0 if self.total_used == 0.0 else float("inf")

    @property
    def breached(self) -> bool:
        return any(budget.breached for budget in self.strategies)

    def by_strategy(self) -> dict[str, StrategyBudget]:
        return {budget.strategy_id: budget for budget in self.strategies}


def build_budgets(
    pnl: PnLMatrix,
    allocations: Mapping[str, float] | None,
    total_budget: float,
    confidence: float = 0.95,
) -> BudgetReport:
    """Split ``total_budget`` by allocation and charge positive marginal ES."""
    if total_budget <= 0:
        raise ValueError("total_budget must be positive")
    allocation_map = dict(allocations or {})
    if any(value < 0 for value in allocation_map.values()):
        raise ValueError("allocation weights must be non-negative")

    strategy_ids = pnl.strategy_ids
    weights = {strategy_id: allocation_map.get(strategy_id, 1.0) for strategy_id in strategy_ids}
    weight_total = sum(weights.values())
    if weight_total <= 0:
        raise ValueError("allocation weights must sum to a positive value")

    es = var_es(pnl.losses(), confidence=confidence).es
    contributions = marginal_es(pnl, confidence=confidence)
    positive_total = sum(max(value, 0.0) for value in contributions.values())

    strategies: list[StrategyBudget] = []
    for strategy_id in strategy_ids:
        budget = total_budget * weights[strategy_id] / weight_total
        raw = max(contributions[strategy_id], 0.0)
        used = es * raw / positive_total if positive_total > 0 else 0.0
        strategies.append(StrategyBudget(strategy_id=strategy_id, budget=budget, used=used))

    return BudgetReport(
        total_budget=total_budget,
        total_used=es,
        strategies=tuple(strategies),
    )


__all__ = ["BudgetReport", "StrategyBudget", "build_budgets"]
