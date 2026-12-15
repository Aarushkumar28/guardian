"""Tests for scenario P&L, VaR/ES, marginal ES and bootstrap confidence intervals."""

from __future__ import annotations

import numpy as np
import pytest
from fixtures import demo_book as fixture_book
from fixtures import market
from numpy.testing import assert_allclose

from guardian_risk.ledger import MANUAL_STRATEGY_ID
from guardian_risk.scenarios import deterministic_grid
from guardian_risk.tail import (
    PnLMatrix,
    bootstrap_ci,
    build_pnl_matrix,
    marginal_es,
    scale_positions,
    var_es,
)


def pnl_fixture() -> PnLMatrix:
    return build_pnl_matrix(fixture_book(), market(), deterministic_grid(horizon_days=5))


def test_pnl_matrix_shape_labels_and_manual_column() -> None:
    pnl = pnl_fixture()
    assert pnl.values.shape == (7, 4)
    assert pnl.strategy_ids == (
        MANUAL_STRATEGY_ID,
        "s-btc-short-vol",
        "s-eth-short-vol",
        "s-trend",
    )
    assert len(pnl.scenario_labels) == 7
    assert pnl.horizon_days == pytest.approx(5)
    assert pnl.simulated is True
    assert_allclose(pnl.total(), pnl.values.sum(axis=1))


def test_base_scenario_is_dominated_by_time_decay() -> None:
    pnl = pnl_fixture()
    base = float(pnl.total()[0])
    worst = float(np.min(pnl.total()))
    assert abs(base) < 0.15 * abs(worst)


def test_short_vol_loses_when_spot_falls_and_iv_rises() -> None:
    pnl = pnl_fixture()
    worst = int(np.argmin(pnl.total()))
    assert pnl.total()[worst] < 0
    btc_short = pnl.strategy_ids.index("s-btc-short-vol")
    eth_short = pnl.strategy_ids.index("s-eth-short-vol")
    trend = pnl.strategy_ids.index("s-trend")
    manual = pnl.strategy_ids.index(MANUAL_STRATEGY_ID)
    assert pnl.values[worst, btc_short] < 0
    assert pnl.values[worst, eth_short] < 0
    assert pnl.values[worst, trend] > 0
    assert pnl.values[worst, manual] < 0


def test_manual_is_included_in_risk() -> None:
    pnl = pnl_fixture()
    manual = pnl.strategy_ids.index(MANUAL_STRATEGY_ID)
    assert np.any(np.abs(pnl.values[:, manual]) > 0)


def test_var_es_ordering_and_floor() -> None:
    losses = np.array([-5.0, -1.0, 0.5, 2.0, 3.0, 4.0, 10.0, 20.0])
    result = var_es(losses, confidence=0.95)
    assert result.es >= result.var >= 0
    assert result.var == pytest.approx(20.0)
    assert result.es == pytest.approx(20.0)
    assert var_es(np.array([-3.0, -1.0]), confidence=0.95).es == 0.0


def test_var_es_tail_average() -> None:
    losses = np.arange(1.0, 101.0)
    result = var_es(losses, confidence=0.95)
    assert result.var == pytest.approx(96.0)
    assert result.es == pytest.approx(np.mean(np.arange(96.0, 101.0)))


def test_var_es_validates_confidence_and_empty_input() -> None:
    with pytest.raises(ValueError, match="confidence"):
        var_es(np.array([1.0]), confidence=1.0)
    with pytest.raises(ValueError, match="confidence"):
        var_es(np.array([1.0]), confidence=0.0)
    with pytest.raises(ValueError, match="empty"):
        var_es(np.array([]), confidence=0.95)


def test_es_scales_linearly_with_book_scale() -> None:
    base = var_es(pnl_fixture().losses(), confidence=0.95)
    half = var_es(
        build_pnl_matrix(
            scale_positions(fixture_book(), 0.5), market(), deterministic_grid(horizon_days=5)
        ).losses(),
        confidence=0.95,
    )
    assert half.es == pytest.approx(0.5 * base.es, rel=1e-9)
    assert half.var == pytest.approx(0.5 * base.var, rel=1e-9)


def test_marginal_es_sums_to_es_and_is_attributed() -> None:
    pnl = pnl_fixture()
    contributions = marginal_es(pnl, confidence=0.95)
    assert set(contributions) == set(pnl.strategy_ids)
    raw_es = float(np.mean(np.sort(-pnl.total())[-1:]))
    assert sum(contributions.values()) == pytest.approx(raw_es)
    assert contributions["s-btc-short-vol"] > 0
    assert contributions["s-eth-short-vol"] > 0
    assert contributions["s-trend"] < 0
    assert contributions[MANUAL_STRATEGY_ID] > 0


def test_marginal_es_rejects_bad_confidence() -> None:
    with pytest.raises(ValueError, match="confidence"):
        marginal_es(pnl_fixture(), confidence=1.2)


def test_bootstrap_ci_is_seeded_and_ordered() -> None:
    losses = np.linspace(-100.0, 100.0, 200)
    first = bootstrap_ci(losses, confidence=0.95, n_boot=200, seed=3)
    second = bootstrap_ci(losses, confidence=0.95, n_boot=200, seed=3)
    third = bootstrap_ci(losses, confidence=0.95, n_boot=200, seed=4)
    assert first.lower <= first.point <= first.upper
    assert (first.lower, first.upper) == (second.lower, second.upper)
    assert first.upper != third.upper
    assert first.n_boot == 200


def test_bootstrap_ci_validates_arguments() -> None:
    losses = np.linspace(0.0, 1.0, 20)
    with pytest.raises(ValueError, match="n_boot"):
        bootstrap_ci(losses, confidence=0.95, n_boot=0, seed=1)
    with pytest.raises(ValueError, match="seed"):
        bootstrap_ci(losses, confidence=0.95, n_boot=10, seed=-1)
    with pytest.raises(ValueError, match="empty"):
        bootstrap_ci(np.array([]), confidence=0.95, n_boot=10, seed=1)


def test_scale_positions_preserves_instruments_and_direction() -> None:
    scaled = scale_positions(fixture_book(), 0.25)
    assert [position.instrument.symbol for position in scaled] == [
        position.instrument.symbol for position in fixture_book()
    ]
    assert scaled[0].size == pytest.approx(-750.0)
    with pytest.raises(ValueError, match="factor"):
        scale_positions(fixture_book(), -1.0)


def test_pnl_matrix_rejects_shape_mismatch() -> None:
    with pytest.raises(ValueError, match="strategy_ids"):
        PnLMatrix(
            values=np.zeros((3, 2)),
            strategy_ids=("a",),
            scenario_labels=("x", "y", "z"),
            horizon_days=1.0,
        )


@pytest.mark.parametrize("bad", [np.inf, -np.inf, np.nan])
def test_var_es_and_bootstrap_reject_non_finite_losses(bad: float) -> None:
    losses = np.array([1.0, bad])
    with pytest.raises(ValueError, match="finite"):
        var_es(losses)
    with pytest.raises(ValueError, match="finite"):
        bootstrap_ci(losses, n_boot=10)
