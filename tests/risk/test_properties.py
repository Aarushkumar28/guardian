"""Hypothesis property tests for risk invariants.

Added incrementally as each module lands: tail scaling, ladder solve, collision
symmetry and the MANUAL suggest-only rule.
"""

from __future__ import annotations

import numpy as np
import pytest
from fixtures import demo_book as book
from fixtures import market
from hypothesis import given, settings
from hypothesis import strategies as st

from guardian_risk.collision import pair_collision
from guardian_risk.ladder import apply_target_scale, solve_scale, targets_from_pnl
from guardian_risk.scenarios import deterministic_grid
from guardian_risk.tail import build_pnl_matrix, scale_positions, var_es


def es_of(scale: float) -> float:
    pnl = build_pnl_matrix(scale_positions(book(), scale), market(), deterministic_grid(5))
    return var_es(pnl.losses(), confidence=0.95).es


@settings(max_examples=25, deadline=None)
@given(factor=st.floats(min_value=0.0, max_value=1.0))
def test_scaling_down_never_raises_es(factor: float) -> None:
    full = es_of(1.0)
    assert es_of(factor) <= full + 1e-6


@settings(max_examples=25, deadline=None)
@given(factor=st.floats(min_value=0.0, max_value=1.0))
def test_es_is_homogeneous_in_book_scale(factor: float) -> None:
    np.testing.assert_allclose(es_of(factor), factor * es_of(1.0), rtol=1e-9, atol=1e-9)


@settings(max_examples=10, deadline=None)
@given(factor=st.floats(min_value=0.0, max_value=2.0))
def test_es_is_non_negative_and_at_least_var(factor: float) -> None:
    pnl = build_pnl_matrix(scale_positions(book(), factor), market(), deterministic_grid(5))
    result = var_es(pnl.losses(), confidence=0.95)
    assert result.es >= result.var >= 0.0


@settings(max_examples=25, deadline=None)
@given(
    pair=st.tuples(
        st.sampled_from(("MANUAL", "s-btc-short-vol", "s-trend")),
        st.sampled_from(("MANUAL", "s-btc-short-vol", "s-trend")),
    )
)
def test_collision_score_is_symmetric_and_bounded(pair: tuple[str, str]) -> None:
    a, b = pair
    scenarios = deterministic_grid(3)
    pnl = build_pnl_matrix(book(), market(), scenarios)
    forward = pair_collision(pnl, scenarios.regimes, a, b)
    backward = pair_collision(pnl, scenarios.regimes, b, a)
    assert 0.0 <= forward.score <= 1.0
    assert forward.score == pytest.approx(backward.score, abs=1e-12)
    assert forward.rho_stress == pytest.approx(backward.rho_stress, abs=1e-12)
    assert forward.jump == pytest.approx(backward.jump, abs=1e-12)
    assert forward.coexceed == pytest.approx(backward.coexceed, abs=1e-12)


@settings(max_examples=20, deadline=None)
@given(fraction=st.floats(min_value=0.2, max_value=1.0))
def test_solved_scale_brings_es_under_budget(fraction: float) -> None:
    scenarios = deterministic_grid(5)
    full_es = var_es(build_pnl_matrix(book(), market(), scenarios).losses(), confidence=0.95).es
    budget = max(fraction * full_es, 1.0)
    targets = targets_from_pnl(book(), market(), scenarios)
    solution = solve_scale(book(), market(), scenarios, budget=budget, targets=targets)
    assert solution.feasible is True
    assert 0.0 <= solution.scale <= 1.0
    assert solution.es_after <= solution.budget + 1e-6


@settings(max_examples=20, deadline=None)
@given(scale=st.floats(min_value=0.0, max_value=1.0))
def test_manual_is_never_auto_reduced(scale: float) -> None:
    scenarios = deterministic_grid(5)
    targets = targets_from_pnl(book(), market(), scenarios)
    suggested = apply_target_scale(book(), scale, targets=targets)
    manual_before = {
        position.instrument.symbol: position.size
        for position in book()
        if position.strategy_id is None
    }
    manual_after = {
        position.instrument.symbol: position.size
        for position in suggested
        if position.strategy_id is None
    }
    assert manual_after == manual_before
    assert set(manual_before) == {"BTCUSD", "ETHUSD"}
