"""Tests for seeded scenario generation."""

from __future__ import annotations

import numpy as np
import pytest
from numpy.testing import assert_allclose

from guardian_risk.regime import RegimeState
from guardian_risk.scenarios import (
    SHOCK_COLUMNS,
    ScenarioHistory,
    ScenarioSet,
    bootstrap_scenarios,
    build_scenarios,
    deterministic_grid,
    stress_weighted_scenarios,
)


def history(rows: int = 60) -> ScenarioHistory:
    rng = np.random.default_rng(11)
    shocks = rng.normal(0.0, 0.02, size=(rows, 4))
    return ScenarioHistory(shocks=shocks.astype(np.float64))


def test_deterministic_grid_has_correlation_one_rows() -> None:
    scenarios = deterministic_grid(horizon_days=5)
    assert scenarios.shocks.shape == (7, 4)
    assert scenarios.shocks.dtype == np.float64
    assert_allclose(scenarios.shocks[0], np.zeros(4))
    assert all(
        row[0] == pytest.approx(row[1]) and row[2] == pytest.approx(row[3])
        for row in scenarios.shocks[1:]
    )
    spot_moves = sorted({row[0] for row in scenarios.shocks[1:]})
    iv_moves = sorted({row[2] for row in scenarios.shocks[1:]})
    assert_allclose(spot_moves, [-0.20, -0.10, -0.05])
    assert_allclose(iv_moves, [0.10, 0.20])
    assert len(scenarios.labels) == 7
    assert len(scenarios.regimes) == 7
    assert scenarios.regimes[0] is RegimeState.CALM
    assert scenarios.regimes[1] is RegimeState.STRESS


def test_bootstrap_is_seeded_and_shape_correct() -> None:
    source = history(80)
    first = bootstrap_scenarios(source, k=25, seed=7, horizon_days=1)
    second = bootstrap_scenarios(source, k=25, seed=7, horizon_days=1)
    third = bootstrap_scenarios(source, k=25, seed=8, horizon_days=1)
    assert first.shocks.shape == (25, 4)
    assert_allclose(first.shocks, second.shocks)
    assert not np.allclose(first.shocks, third.shocks)
    assert len(first.labels) == 25
    assert len(first.regimes) == 25


def test_bootstrap_scales_with_horizon() -> None:
    source = ScenarioHistory(shocks=np.full((5, 4), 0.01, dtype=np.float64))
    scenarios = bootstrap_scenarios(source, k=10, seed=1, horizon_days=4)
    assert_allclose(scenarios.shocks, 0.02)


def test_bootstrap_preserves_historical_regimes() -> None:
    source = history(20)
    regimes = [RegimeState.STRESS if index % 2 else RegimeState.CALM for index in range(20)]
    scenarios = bootstrap_scenarios(source, k=20, seed=3, horizon_days=1, regimes=regimes)
    assert set(scenarios.regimes) <= {RegimeState.CALM, RegimeState.STRESS}


def test_stress_weighting_draws_at_least_the_requested_fraction() -> None:
    source = history(100)
    regimes = [RegimeState.STRESS] * 30 + [RegimeState.CALM] * 70
    scenarios = stress_weighted_scenarios(
        source,
        regimes,
        k=40,
        seed=5,
        horizon_days=1,
        stress_fraction=0.75,
    )
    stress_count = sum(state is RegimeState.STRESS for state in scenarios.regimes)
    assert stress_count >= 30
    assert len(scenarios.regimes) == 40


def test_stress_weighting_falls_back_when_no_stress_history() -> None:
    source = history(20)
    regimes = [RegimeState.CALM] * 20
    scenarios = stress_weighted_scenarios(source, regimes, k=10, seed=1, horizon_days=1)
    assert len(scenarios.shocks) == 10


def test_build_scenarios_combines_all_sources_and_is_reproducible() -> None:
    source = history(40)
    regimes = [RegimeState.STRESS if index < 10 else RegimeState.CALM for index in range(40)]
    first = build_scenarios(
        source,
        k_per_source=10,
        seed=42,
        horizon_days=3,
        regimes=regimes,
    )
    second = build_scenarios(
        source,
        k_per_source=10,
        seed=42,
        horizon_days=3,
        regimes=regimes,
    )
    assert first.shocks.shape == (27, 4)
    assert_allclose(first.shocks, second.shocks)
    assert first.regimes == second.regimes
    assert first.source == "mixed"


def test_scenario_set_validates_shapes() -> None:
    with pytest.raises(ValueError, match="4"):
        ScenarioSet(
            shocks=np.zeros((5, 3)),
            horizon_days=1,
            labels=("a",) * 5,
            regimes=(RegimeState.NORMAL,) * 5,
            source="bad",
        )
    with pytest.raises(ValueError, match="labels"):
        ScenarioSet(
            shocks=np.zeros((5, 4)),
            horizon_days=1,
            labels=("a",) * 4,
            regimes=(RegimeState.NORMAL,) * 5,
            source="bad",
        )


def test_scenario_set_validates_horizon_and_regimes() -> None:
    with pytest.raises(ValueError, match="horizon_days"):
        ScenarioSet(
            shocks=np.zeros((5, 4)),
            horizon_days=0,
            labels=("a",) * 5,
            regimes=(RegimeState.NORMAL,) * 5,
            source="bad",
        )
    with pytest.raises(ValueError, match="regimes"):
        ScenarioSet(
            shocks=np.zeros((5, 4)),
            horizon_days=1,
            labels=("a",) * 5,
            regimes=(RegimeState.NORMAL,) * 4,
            source="bad",
        )
    assert len(deterministic_grid(1)) == 7


def test_bootstrap_rejects_regime_length_mismatch() -> None:
    with pytest.raises(ValueError, match="regimes"):
        bootstrap_scenarios(history(10), k=3, seed=1, horizon_days=1, regimes=[RegimeState.CALM])


def test_stress_weighting_rejects_bad_fraction_and_regime_length() -> None:
    source = history(10)
    with pytest.raises(ValueError, match="stress_fraction"):
        stress_weighted_scenarios(
            source, [RegimeState.NORMAL] * 10, k=3, seed=1, horizon_days=1, stress_fraction=1.5
        )
    with pytest.raises(ValueError, match="regimes"):
        stress_weighted_scenarios(source, [RegimeState.NORMAL] * 9, k=3, seed=1, horizon_days=1)


def test_seeded_sources_reject_bad_seed_and_horizon() -> None:
    with pytest.raises(ValueError, match="seed"):
        bootstrap_scenarios(history(10), k=3, seed=-1, horizon_days=1)
    with pytest.raises(ValueError, match="horizon_days"):
        bootstrap_scenarios(history(10), k=3, seed=1, horizon_days=0)


def test_history_validates_shape_and_dates() -> None:
    with pytest.raises(ValueError, match="4"):
        ScenarioHistory(shocks=np.zeros((3, 2)))
    with pytest.raises(ValueError, match="dates"):
        ScenarioHistory(
            shocks=np.zeros((2, 4)),
            dates=np.array([], dtype="datetime64[D]"),
        )


def test_bootstrap_rejects_empty_history_and_bad_k() -> None:
    with pytest.raises(ValueError, match="history"):
        bootstrap_scenarios(ScenarioHistory(shocks=np.zeros((0, 4))), k=3, seed=1, horizon_days=1)
    with pytest.raises(ValueError, match="k"):
        bootstrap_scenarios(history(), k=0, seed=1, horizon_days=1)


def test_shock_columns_are_stable() -> None:
    assert SHOCK_COLUMNS == ("dlogS_BTC", "dlogS_ETH", "dIV_BTC", "dIV_ETH")
