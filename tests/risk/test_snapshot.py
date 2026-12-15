"""Tests for the end-to-end risk snapshot."""

from __future__ import annotations

import math

import numpy as np
import pytest
from fixtures import demo_book, demo_scenarios, market

from guardian_risk import snapshot
from guardian_risk.models import ConfidenceLevel, LadderLevel
from guardian_risk.snapshot import RiskSnapshot


def test_snapshot_is_reproducible_for_a_fixed_seed() -> None:
    first = snapshot(demo_book(), market(), seed=11, k=300)
    second = snapshot(demo_book(), market(), seed=11, k=300)
    assert isinstance(first, RiskSnapshot)
    assert first.report.es95 == second.report.es95
    assert first.report.ci_low == second.report.ci_low
    assert [pair.score for pair in first.collision.pairs] == [
        pair.score for pair in second.collision.pairs
    ]
    assert first.seed == 11
    assert first.simulated is True


def test_different_seeds_change_the_estimate() -> None:
    first = snapshot(demo_book(), market(), seed=11, k=300)
    second = snapshot(demo_book(), market(), seed=12, k=300)
    assert first.report.es95 != second.report.es95


def test_snapshot_tail_size_and_confidence() -> None:
    result = snapshot(demo_book(), market(), seed=11, k=300)
    assert result.report.es95 > 0
    assert result.report.var95 >= 0
    assert result.tail_size == math.ceil(0.05 * 300)
    assert result.report.confidence is ConfidenceLevel.LOW
    assert result.report.ci_low <= result.report.ci_high

    large = snapshot(demo_book(), market(), seed=11, k=3_000)
    assert large.tail_size == 150
    assert large.report.confidence is ConfidenceLevel.HIGH


def test_snapshot_contributions_and_shares() -> None:
    result = snapshot(demo_book(), market(), seed=11, k=300)
    assert set(result.report.contributions) == set(result.strategy_ids)
    assert sum(result.report.contributions.values()) == pytest.approx(result.report.es95)
    assert sum(result.report.shares.values()) == pytest.approx(1.0)
    assert all(share >= 0 for share in result.report.shares.values())


def test_snapshot_collisions_cover_all_pairs() -> None:
    result = snapshot(demo_book(), market(), seed=11, k=300)
    expected = len(result.strategy_ids) * (len(result.strategy_ids) - 1) // 2
    assert len(result.collision.pairs) == expected
    for pair in result.collision.pairs:
        assert -1.0 <= pair.rho_calm <= 1.0
        assert -1.0 <= pair.rho_stress <= 1.0
        assert pair.jump == pytest.approx(pair.rho_stress - pair.rho_calm)


def test_snapshot_ladder_uses_ninety_percent_default_budget() -> None:
    result = snapshot(demo_book(), market(), seed=11, k=300)
    assert result.budget == pytest.approx(0.9 * result.report.es95)
    assert result.ladder.level is LadderLevel.RED
    assert result.ladder.utilization == pytest.approx(result.report.es95 / result.budget)
    assert result.ladder.rule in ("budget_breach", "all_contributors", "none")
    assert "MANUAL" not in result.ladder.targets


def test_snapshot_honours_explicit_budget_and_scenarios() -> None:
    scenarios = demo_scenarios(k=400, seed=9)
    result = snapshot(
        demo_book(),
        market(),
        seed=9,
        scenarios=scenarios,
        total_budget=1_000_000.0,
    )
    assert result.n_scenarios == 400
    assert result.budget == 1_000_000.0
    assert result.ladder.level is LadderLevel.GREEN
    assert result.ladder.rule == "none"


def test_snapshot_validation() -> None:
    with pytest.raises(ValueError, match="seed"):
        snapshot(demo_book(), market(), seed=-1, k=300)
    with pytest.raises(ValueError, match="k"):
        snapshot(demo_book(), market(), seed=1, k=0)
    with pytest.raises(ValueError, match="horizon"):
        snapshot(demo_book(), market(), seed=1, k=300, horizon_days=0)
    with pytest.raises(ValueError, match="confidence"):
        snapshot(demo_book(), market(), seed=1, k=300, confidence=1.5)


def test_snapshot_accepts_history_and_derives_regimes() -> None:
    from guardian_risk.regime import RegimeState
    from guardian_risk.scenarios import ScenarioHistory

    shocks = np.random.default_rng(3).normal(0.0, 0.02, size=(120, 4))
    result = snapshot(demo_book(), market(), seed=5, k=200, history=ScenarioHistory(shocks=shocks))
    assert result.n_scenarios == 200
    assert result.report.es95 >= 0
    regimes = [RegimeState.STRESS] * 120
    labelled = snapshot(
        demo_book(),
        market(),
        seed=5,
        k=200,
        history=ScenarioHistory(shocks=shocks),
        history_regimes=regimes,
    )
    assert labelled.n_scenarios == 200
