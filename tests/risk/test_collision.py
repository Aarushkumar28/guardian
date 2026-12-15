"""Tests for regime-conditional collision detection."""

from __future__ import annotations

import numpy as np
import pytest
from fixtures import demo_book, demo_scenarios, market, short_eth_hedge_book

from guardian_risk.collision import collision_report, pair_collision
from guardian_risk.ledger import (
    MANUAL_STRATEGY_ID,
    StrategyExposure,
    UnderlyingExposure,
    exposure_vectors,
)
from guardian_risk.models import Instrument, InstrumentKind, Position
from guardian_risk.regime import RegimeState
from guardian_risk.scenarios import ScenarioHistory, bootstrap_scenarios
from guardian_risk.tail import PnLMatrix, build_pnl_matrix


def scenarios() -> tuple[np.ndarray, list[RegimeState]]:
    rng = np.random.default_rng(21)
    common = rng.normal(0.0, 0.025, size=60)
    eth = 0.7 * common + 0.3 * rng.normal(0.0, 0.02, size=60)
    shocks = np.column_stack(
        [
            common,
            eth,
            -1.5 * common + rng.normal(0.0, 0.01, size=60),
            -1.5 * eth + rng.normal(0.0, 0.01, size=60),
        ]
    ).astype(np.float64)
    regimes = [RegimeState.STRESS if index % 2 == 0 else RegimeState.CALM for index in range(60)]
    return shocks, regimes


def scenario_inputs(positions: list[Position] | None = None) -> tuple[PnLMatrix, list[RegimeState]]:
    shocks, regimes = scenarios()
    scenario_set = bootstrap_scenarios(
        ScenarioHistory(shocks=shocks), k=60, seed=5, horizon_days=1, regimes=regimes
    )
    pnl = build_pnl_matrix(positions or demo_book(), market(), scenario_set)
    return pnl, list(scenario_set.regimes)


def report():
    pnl, regimes = scenario_inputs()
    return collision_report(
        pnl,
        regimes,
        exposures=exposure_vectors(
            demo_book(),
            market(),
            allocations={"s-btc-short-vol": 300_000, "s-trend": 100_000},
        ),
    )


def test_all_unordered_pairs_are_reported_once() -> None:
    result = report()
    ids = ("MANUAL", "s-btc-short-vol", "s-eth-short-vol", "s-trend")
    expected = {(a, b) for index, a in enumerate(ids) for b in ids[index + 1 :]}
    assert {(pair.a, pair.b) for pair in result.pairs} == expected
    assert all(pair.a < pair.b for pair in result.pairs)


def test_score_and_correlations_are_bounded() -> None:
    for pair in report().pairs:
        assert 0.0 <= pair.score <= 1.0
        assert -1.0 <= pair.rho_calm <= 1.0
        assert -1.0 <= pair.rho_stress <= 1.0
        assert -1.0 <= pair.jump <= 1.0
        assert pair.jump == pytest.approx(pair.rho_stress - pair.rho_calm)
        assert -1.0 <= pair.cos <= 1.0
        assert 0.0 <= pair.coexceed <= 1.0
        assert pair.reason


def test_short_vol_sellers_correlate_in_stress() -> None:
    pair = pair_collision(*scenario_inputs(), "s-btc-short-vol", "s-eth-short-vol")
    assert pair.rho_stress > 0


def test_short_eth_hedge_has_negative_stress_correlation() -> None:
    pnl, regimes = scenario_inputs(short_eth_hedge_book())
    pair = pair_collision(pnl, regimes, "s-eth-short-vol", MANUAL_STRATEGY_ID)
    assert pair.rho_stress < 0


def test_pair_collision_is_symmetric() -> None:
    inputs = scenario_inputs()
    forward = pair_collision(*inputs, "s-btc-short-vol", "s-trend")
    backward = pair_collision(*inputs, "s-trend", "s-btc-short-vol")
    assert forward.score == pytest.approx(backward.score)
    assert forward.rho_calm == pytest.approx(backward.rho_calm)
    assert forward.rho_stress == pytest.approx(backward.rho_stress)
    assert forward.jump == pytest.approx(backward.jump)
    assert forward.cos == pytest.approx(backward.cos)
    assert forward.coexceed == pytest.approx(backward.coexceed)


def test_jump_is_stress_minus_calm_and_in_reason() -> None:
    pair = pair_collision(*scenario_inputs(), "s-btc-short-vol", "s-trend")
    assert pair.jump == pytest.approx(pair.rho_stress - pair.rho_calm)
    assert -2.0 <= pair.jump <= 2.0
    assert "jump" in pair.reason


def test_insufficient_regime_observations_fall_back_to_zero() -> None:
    shocks, _ = scenarios()
    regimes = [RegimeState.STRESS] * 60
    scenario_set = bootstrap_scenarios(
        ScenarioHistory(shocks=shocks), k=60, seed=5, horizon_days=1, regimes=regimes
    )
    pnl = build_pnl_matrix(demo_book(), market(), scenario_set)
    pair = pair_collision(pnl, scenario_set.regimes, "s-btc-short-vol", "s-eth-short-vol")
    assert pair.rho_calm == 0.0
    assert pair.rho_stress != 0.0


def test_unknown_strategy_raises() -> None:
    inputs = scenario_inputs()
    with pytest.raises(ValueError, match="unknown"):
        pair_collision(*inputs, "s-btc-short-vol", "s-missing")


def test_collision_report_validates_regime_length() -> None:
    pnl, regimes = scenario_inputs()
    with pytest.raises(ValueError, match="regimes"):
        collision_report(pnl, regimes[:-1])


def test_collision_without_exposures_uses_correlations_only() -> None:
    pnl, regimes = scenario_inputs()
    pair = pair_collision(pnl, regimes, "s-btc-short-vol", "s-eth-short-vol")
    assert pair.cos == 0.0
    assert 0.0 <= pair.score <= 1.0


def test_zero_variance_column_and_zero_exposure_are_safe() -> None:
    values = np.zeros((10, 3), dtype=np.float64)
    values[:, 0] = 1.0
    values[:, 1] = np.linspace(-1.0, 1.0, 10)
    values[:, 2] = np.linspace(1.0, -1.0, 10)
    pnl = PnLMatrix(
        values=values,
        strategy_ids=("flat", "up", "down"),
        scenario_labels=tuple(f"row_{index}" for index in range(10)),
        horizon_days=1.0,
    )
    regimes = [RegimeState.STRESS] * 10
    zero_exposure = StrategyExposure(
        strategy_id="flat",
        allocation=1.0,
        by_underlying={"BTC": UnderlyingExposure("BTC", 0.0, 0.0, 0.0, 0.0)},
    )
    pair = pair_collision(pnl, regimes, "flat", "up", exposures=[zero_exposure])
    assert pair.rho_stress == 0.0
    assert pair.cos == 0.0
    assert pair.score == 0.0


def test_trend_proxy_is_a_stress_hedge_but_not_a_perfect_mirror() -> None:
    scenario_set = demo_scenarios(k=600, seed=11)
    pnl = build_pnl_matrix(demo_book(), market(), scenario_set)
    pair = pair_collision(pnl, scenario_set.regimes, "s-btc-short-vol", "s-trend")
    assert pair.rho_stress < -0.5
    assert pair.rho_stress > -1.0
    assert pair.jump < 0.0


def test_no_demo_pair_has_absolute_correlation_one() -> None:
    pnl, regimes = scenario_inputs()
    report = collision_report(
        pnl,
        regimes,
        exposures=exposure_vectors(
            demo_book(),
            market(),
            allocations={"s-btc-short-vol": 300_000, "s-trend": 100_000},
        ),
    )
    for pair in report.pairs:
        assert abs(pair.rho_calm) < 1.0 - 1e-9
        assert abs(pair.rho_stress) < 1.0 - 1e-9
        assert abs(pair.jump) < 2.0 - 1e-9


def test_identical_strategies_are_perfectly_correlated() -> None:
    instrument = Instrument(
        symbol="BTCUSD", underlying="BTC", kind=InstrumentKind.PERP, multiplier=1.0
    )
    book = [
        Position(strategy_id="a", instrument=instrument, size=1.0, avg_price=100_000),
        Position(strategy_id="b", instrument=instrument, size=1.0, avg_price=100_000),
    ]
    shocks, regimes = scenarios()
    scenario_set = bootstrap_scenarios(
        ScenarioHistory(shocks=shocks), k=60, seed=5, horizon_days=1, regimes=regimes
    )
    pnl = build_pnl_matrix(book, market(), scenario_set)
    pair = pair_collision(pnl, scenario_set.regimes, "a", "b")
    assert pair.rho_calm == pytest.approx(1.0)
    assert pair.rho_stress == pytest.approx(1.0)
