"""Tests for the intervention ladder, target selection and ES scale solver."""

from __future__ import annotations

import pytest
from fixtures import demo_book as book
from fixtures import market

from guardian_risk.budgets import BudgetReport, StrategyBudget
from guardian_risk.ladder import (
    ALL_CONTRIBUTORS,
    BUDGET_BREACH,
    NO_ACTION,
    UNIFORM,
    LadderPolicy,
    TargetSelection,
    apply_target_scale,
    ladder_decision,
    ladder_level,
    resolve_scale,
    select_targets,
    solve_scale,
    target_strategies,
    targets_from_pnl,
)
from guardian_risk.ledger import MANUAL_STRATEGY_ID
from guardian_risk.models import LadderLevel, Position
from guardian_risk.scenarios import deterministic_grid
from guardian_risk.tail import build_pnl_matrix, var_es

WEIGHTS = {
    "s-btc-short-vol": 4.0,
    "s-eth-short-vol": 3.0,
    "s-trend": 2.0,
    MANUAL_STRATEGY_ID: 1.0,
}


def scenarios():
    return deterministic_grid(5)


def es_of(positions: list[Position], confidence: float = 0.95) -> float:
    return var_es(build_pnl_matrix(positions, market(), scenarios()).losses(), confidence).es


def pnl():
    return build_pnl_matrix(book(), market(), scenarios())


def test_level_entry_thresholds() -> None:
    assert ladder_level(0.50) is LadderLevel.GREEN
    assert ladder_level(0.79) is LadderLevel.GREEN
    assert ladder_level(0.80) is LadderLevel.AMBER
    assert ladder_level(0.99) is LadderLevel.AMBER
    assert ladder_level(1.00) is LadderLevel.RED
    assert ladder_level(1.40) is LadderLevel.RED


def test_red_hysteresis_exits_only_below_ninety_percent() -> None:
    assert ladder_level(0.95, previous=LadderLevel.RED) is LadderLevel.RED
    assert ladder_level(0.90, previous=LadderLevel.RED) is LadderLevel.RED
    assert ladder_level(0.89, previous=LadderLevel.RED) is LadderLevel.AMBER


def test_amber_hysteresis_exits_only_below_seventy_percent() -> None:
    assert ladder_level(0.75, previous=LadderLevel.AMBER) is LadderLevel.AMBER
    assert ladder_level(0.70, previous=LadderLevel.AMBER) is LadderLevel.AMBER
    assert ladder_level(0.69, previous=LadderLevel.AMBER) is LadderLevel.GREEN


def test_green_upgrades_immediately_at_eighty_percent() -> None:
    assert ladder_level(0.80, previous=LadderLevel.GREEN) is LadderLevel.AMBER


def test_policy_validation() -> None:
    with pytest.raises(ValueError, match="thresholds"):
        LadderPolicy(green_exit=0.9, amber_enter=0.8)
    with pytest.raises(ValueError, match="red_exit"):
        LadderPolicy(red_exit=1.1, red_enter=1.0)


def test_targets_are_positive_contributors_excluding_manual() -> None:
    targets = target_strategies(pnl(), confidence=0.95)
    assert MANUAL_STRATEGY_ID not in targets
    assert "s-btc-short-vol" in targets
    assert "s-eth-short-vol" in targets
    assert "s-trend" not in targets


def test_select_targets_orders_breaches_by_excess_and_excludes_manual() -> None:
    budgets = BudgetReport(
        total_budget=1_000,
        total_used=309,
        strategies=(
            StrategyBudget("s-btc-short-vol", 10, 30),
            StrategyBudget("s-eth-short-vol", 100, 130),
            StrategyBudget("s-trend", 100, 50),
            StrategyBudget(MANUAL_STRATEGY_ID, 10, 99),
        ),
    )
    selection = select_targets(budgets, pnl())
    assert selection.rule == BUDGET_BREACH
    assert selection.targets == ("s-eth-short-vol", "s-btc-short-vol")
    assert MANUAL_STRATEGY_ID not in selection.targets


def test_select_targets_uniform_flag_keeps_old_behaviour() -> None:
    budgets = BudgetReport(
        total_budget=1_000,
        total_used=309,
        strategies=(StrategyBudget("s-btc-short-vol", 10, 30),),
    )
    selection = select_targets(budgets, pnl(), uniform=True)
    assert selection.rule == UNIFORM
    assert selection.targets == target_strategies(pnl())


def test_select_targets_falls_back_when_nothing_is_breached() -> None:
    budgets = BudgetReport(
        total_budget=10_000,
        total_used=100,
        strategies=(
            StrategyBudget("s-btc-short-vol", 4_000, 50),
            StrategyBudget("s-eth-short-vol", 3_000, 50),
            StrategyBudget("s-trend", 2_000, 0),
            StrategyBudget(MANUAL_STRATEGY_ID, 1_000, 0),
        ),
    )
    selection = select_targets(budgets, pnl())
    assert selection.rule == ALL_CONTRIBUTORS
    assert selection.targets == target_strategies(pnl())


def test_apply_target_scale_leaves_manual_and_hedges_untouched() -> None:
    scaled = apply_target_scale(book(), 0.0, targets=("s-btc-short-vol",))
    by_symbol = {position.instrument.symbol: position for position in scaled}
    assert by_symbol["call-BTC-105000"].size == pytest.approx(0.0)
    assert by_symbol["put-BTC-95000"].size == pytest.approx(0.0)
    assert by_symbol["ETHUSD"].size == pytest.approx(-10.0)
    assert by_symbol["BTCUSD"].size == pytest.approx(1.0)
    assert by_symbol["BTC-TREND-PROXY"].size == pytest.approx(12_000.0)


def test_solve_scale_returns_one_when_already_under_budget() -> None:
    solution = solve_scale(book(), market(), scenarios(), budget=es_of(book()) + 1_000)
    assert solution.scale == pytest.approx(1.0)
    assert solution.feasible is True
    assert solution.es_after <= solution.budget


def test_solve_scale_brings_es_under_budget() -> None:
    full = es_of(book())
    targets = target_strategies(pnl())
    zeroed = apply_target_scale(book(), 0.0, targets=targets)
    floor = es_of(zeroed)
    budget = floor + 0.6 * (full - floor)
    solution = solve_scale(book(), market(), scenarios(), budget=budget, targets=targets)
    assert 0.0 <= solution.scale < 1.0
    assert solution.feasible is True
    assert solution.es_after <= budget + 1e-6
    assert solution.iterations > 0


def test_resolve_scale_escalates_when_breach_selection_is_infeasible() -> None:
    full = es_of(book())
    solution, selection = resolve_scale(
        book(),
        market(),
        scenarios(),
        full * 0.95,
        TargetSelection(targets=("s-trend",), rule=BUDGET_BREACH),
    )
    assert selection.rule == ALL_CONTRIBUTORS
    assert "s-trend" not in selection.targets
    assert "s-btc-short-vol" in selection.targets
    assert solution.feasible is True
    assert solution.es_after <= full * 0.95 + 1e-6


def test_solve_scale_is_infeasible_when_manual_alone_breaches() -> None:
    eth_perp = book()[-2].instrument
    manual_only = [Position(strategy_id=None, instrument=eth_perp, size=100.0, avg_price=4_000)]
    budget = es_of(manual_only) * 0.5
    solution = solve_scale(manual_only, market(), scenarios(), budget=budget)
    assert solution.feasible is False
    assert solution.scale == 0.0


def test_solve_scale_validation() -> None:
    with pytest.raises(ValueError, match="budget"):
        solve_scale(book(), market(), scenarios(), budget=0.0)
    with pytest.raises(ValueError, match="targets"):
        solve_scale(book(), market(), scenarios(), budget=1_000, targets=("s-missing",))
    with pytest.raises(ValueError, match="MANUAL"):
        solve_scale(book(), market(), scenarios(), budget=1_000, targets=(MANUAL_STRATEGY_ID,))
    with pytest.raises(ValueError, match="confidence"):
        solve_scale(book(), market(), scenarios(), budget=1_000, confidence=0.0)


def test_solve_scale_with_no_targets_is_infeasible() -> None:
    full = es_of(book())
    solution = solve_scale(book(), market(), scenarios(), budget=full * 0.5, targets=())
    assert solution.feasible is False
    assert solution.scale == 0.0


def test_apply_target_scale_validation() -> None:
    with pytest.raises(ValueError, match="scale"):
        apply_target_scale(book(), 1.5, targets=("s-trend",))
    with pytest.raises(ValueError, match="MANUAL"):
        apply_target_scale(book(), 0.5, targets=(MANUAL_STRATEGY_ID,))


def test_targets_from_pnl_matches_target_strategies() -> None:
    assert targets_from_pnl(book(), market(), scenarios()) == target_strategies(pnl())


def test_ladder_decision_at_red_suggests_scale_and_excludes_manual() -> None:
    full = es_of(book())
    decision = ladder_decision(
        book(),
        market(),
        scenarios(),
        total_budget=full * 0.9,
        allocations=WEIGHTS,
    )
    assert decision.level is LadderLevel.RED
    assert decision.feasible is True
    assert decision.scale < 1.0
    assert MANUAL_STRATEGY_ID not in decision.targets
    assert decision.rule in (BUDGET_BREACH, ALL_CONTRIBUTORS)
    assert len(decision.usage) == 4
    assert decision.es_after <= decision.budget + 1e-6
    assert "rule" in decision.reason


def test_ladder_decision_uniform_flag_uses_all_contributors() -> None:
    full = es_of(book())
    decision = ladder_decision(
        book(),
        market(),
        scenarios(),
        total_budget=full * 0.9,
        allocations=WEIGHTS,
        uniform=True,
    )
    assert decision.rule == UNIFORM
    assert decision.targets == target_strategies(pnl())
    assert MANUAL_STRATEGY_ID not in decision.targets


def test_ladder_decision_is_affirmative_at_green() -> None:
    full = es_of(book())
    decision = ladder_decision(
        book(),
        market(),
        scenarios(),
        total_budget=full * 3.0,
        allocations=WEIGHTS,
    )
    assert decision.level is LadderLevel.GREEN
    assert decision.scale == pytest.approx(1.0)
    assert decision.targets == ()
    assert decision.rule == NO_ACTION
    assert decision.feasible is True


def test_manual_sizes_are_never_changed_by_a_decision() -> None:
    full = es_of(book())
    decision = ladder_decision(
        book(),
        market(),
        scenarios(),
        total_budget=full * 0.9,
        allocations=WEIGHTS,
    )
    suggested = apply_target_scale(book(), decision.scale, targets=decision.targets)
    manual_before = [position for position in book() if position.strategy_id is None]
    manual_after = [position for position in suggested if position.strategy_id is None]
    assert [(p.instrument.symbol, p.size) for p in manual_after] == [
        (p.instrument.symbol, p.size) for p in manual_before
    ]


def test_decision_rejects_bad_confidence() -> None:
    with pytest.raises(ValueError, match="confidence"):
        ladder_decision(book(), market(), scenarios(), total_budget=1_000, confidence=1.0)


def test_manual_breach_is_a_separate_suggestion_never_a_target() -> None:
    full = es_of(book())
    decision = ladder_decision(
        book(),
        market(),
        scenarios(),
        total_budget=full * 0.9,
        allocations=WEIGHTS,
    )
    assert decision.manual_breach is True
    assert "MANUAL" in decision.manual_reason
    assert "manual review" in decision.manual_reason
    assert "never auto-reduced" in decision.manual_reason
    assert MANUAL_STRATEGY_ID not in decision.targets
    suggested = apply_target_scale(book(), decision.scale, targets=decision.targets)
    manual_before = [position.size for position in book() if position.strategy_id is None]
    manual_after = [position.size for position in suggested if position.strategy_id is None]
    assert manual_after == manual_before


def test_no_manual_suggestion_when_manual_is_within_budget() -> None:
    full = es_of(book())
    allocations = {**WEIGHTS, MANUAL_STRATEGY_ID: 100.0}
    decision = ladder_decision(
        book(),
        market(),
        scenarios(),
        total_budget=full * 3.0,
        allocations=allocations,
    )
    assert decision.level is LadderLevel.GREEN
    assert decision.manual_breach is False
    assert decision.manual_reason == ""


def test_manual_zero_allocation_reports_no_budget_without_infinity_text() -> None:
    full = es_of(book())
    decision = ladder_decision(
        book(),
        market(),
        scenarios(),
        total_budget=full * 0.9,
        allocations={**WEIGHTS, MANUAL_STRATEGY_ID: 0.0},
    )
    assert decision.manual_breach is True
    assert "inf" not in decision.manual_reason.lower()
    assert "no allocated budget" in decision.manual_reason
    assert MANUAL_STRATEGY_ID not in decision.targets


def test_optional_dwell_blocks_fast_downgrades_without_changing_defaults() -> None:
    from guardian_risk.ladder import ladder_level
    from guardian_risk.models import LadderLevel

    assert ladder_level(0.5, LadderLevel.AMBER) == LadderLevel.GREEN
    for age in range(4):
        assert (
            ladder_level(0.5, LadderLevel.AMBER, min_dwell_ticks=4, ticks_in_level=age)
            == LadderLevel.AMBER
        )
    assert (
        ladder_level(0.5, LadderLevel.AMBER, min_dwell_ticks=4, ticks_in_level=4)
        == LadderLevel.GREEN
    )
    assert (
        ladder_level(1.1, LadderLevel.GREEN, min_dwell_ticks=4, ticks_in_level=0) == LadderLevel.RED
    )


def test_snapshot_forwards_dwell_state() -> None:
    from fixtures import demo_book, market

    from guardian_risk import snapshot
    from guardian_risk.models import LadderLevel

    result = snapshot(
        demo_book(),
        market(),
        11,
        k=100,
        total_budget=1_000_000,
        previous_ladder=LadderLevel.AMBER,
        min_dwell_ticks=4,
        ticks_in_level=1,
    )
    assert result.ladder.level == LadderLevel.AMBER
