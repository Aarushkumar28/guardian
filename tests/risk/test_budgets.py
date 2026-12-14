"""Tests for ES budget allocation and utilisation."""

from __future__ import annotations

import numpy as np
import pytest
from fixtures import demo_book, market, short_eth_hedge_book

from guardian_risk.budgets import build_budgets
from guardian_risk.ledger import MANUAL_STRATEGY_ID
from guardian_risk.scenarios import deterministic_grid
from guardian_risk.tail import build_pnl_matrix, var_es

WEIGHTS = {
    "s-btc-short-vol": 4.0,
    "s-eth-short-vol": 3.0,
    "s-trend": 2.0,
    MANUAL_STRATEGY_ID: 1.0,
}


def pnl(book=None):
    return build_pnl_matrix(book or demo_book(), market(), deterministic_grid(5))


def test_budgets_are_split_by_allocation() -> None:
    report = build_budgets(pnl(), allocations=WEIGHTS, total_budget=50_000)
    by_id = report.by_strategy()
    assert by_id["s-btc-short-vol"].budget == pytest.approx(20_000)
    assert by_id["s-eth-short-vol"].budget == pytest.approx(15_000)
    assert by_id["s-trend"].budget == pytest.approx(10_000)
    assert by_id[MANUAL_STRATEGY_ID].budget == pytest.approx(5_000)
    assert report.total_budget == pytest.approx(50_000)


def test_used_sums_to_es95() -> None:
    matrix = pnl()
    es = var_es(matrix.losses(), confidence=0.95).es
    report = build_budgets(
        matrix, allocations={strategy: 1.0 for strategy in WEIGHTS}, total_budget=50_000
    )
    assert report.total_used == pytest.approx(es)
    assert sum(budget.used for budget in report.strategies) == pytest.approx(es)
    assert report.utilization == pytest.approx(es / 50_000)


def test_long_gamma_proxy_uses_zero_budget() -> None:
    report = build_budgets(
        pnl(), allocations={strategy: 1.0 for strategy in WEIGHTS}, total_budget=50_000
    )
    by_id = report.by_strategy()
    assert by_id["s-trend"].used == 0.0
    assert by_id["s-trend"].utilization == 0.0
    assert by_id[MANUAL_STRATEGY_ID].used > 0.0


def test_short_eth_hedge_uses_zero_budget() -> None:
    report = build_budgets(
        pnl(short_eth_hedge_book()),
        allocations={strategy: 1.0 for strategy in WEIGHTS},
        total_budget=50_000,
    )
    by_id = report.by_strategy()
    assert by_id[MANUAL_STRATEGY_ID].used == 0.0
    assert by_id[MANUAL_STRATEGY_ID].utilization == 0.0


def test_breach_detection() -> None:
    report = build_budgets(
        pnl(), allocations={strategy: 1.0 for strategy in WEIGHTS}, total_budget=1_000
    )
    assert report.breached is True
    assert any(budget.breached for budget in report.strategies)
    assert report.utilization > 1.0


def test_missing_allocation_defaults_to_unit_weight() -> None:
    report = build_budgets(pnl(), allocations=None, total_budget=40_000)
    assert len(report.strategies) == 4
    assert all(budget.budget == pytest.approx(10_000) for budget in report.strategies)


def test_zero_allocation_with_usage_is_breached() -> None:
    allocations = {strategy: 1.0 for strategy in WEIGHTS}
    allocations["s-btc-short-vol"] = 0.0
    report = build_budgets(pnl(), allocations=allocations, total_budget=10_000)
    by_id = report.by_strategy()
    assert by_id["s-btc-short-vol"].budget == 0.0
    assert by_id["s-btc-short-vol"].used > 0
    assert by_id["s-btc-short-vol"].breached is True
    assert np.isinf(by_id["s-btc-short-vol"].utilization)


def test_budget_validation() -> None:
    with pytest.raises(ValueError, match="total_budget"):
        build_budgets(pnl(), allocations={}, total_budget=0)
    with pytest.raises(ValueError, match="allocation"):
        build_budgets(pnl(), allocations={"s-trend": -1.0}, total_budget=10_000)
    with pytest.raises(ValueError, match="allocation"):
        build_budgets(
            pnl(),
            allocations={strategy: 0.0 for strategy in WEIGHTS},
            total_budget=10_000,
        )
