"""Tests for empirical collision from a dated P&L series."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from guardian_risk.collision import DatedPnL, empirical_collision
from guardian_risk.regime import RegimeState

CALM = (RegimeState.CALM,) * 10
STRESS = (RegimeState.STRESS,) * 10
REGIMES = CALM + STRESS


def dates(rows: int) -> tuple[date, ...]:
    start = date(2026, 1, 5)
    return tuple(start + timedelta(days=index) for index in range(rows))


def pair(report, a: str, b: str):
    matches = [item for item in report.pairs if {item.a, item.b} == {a, b}]
    assert len(matches) == 1
    return matches[0]


def test_identical_and_mirrored_series_have_expected_correlations() -> None:
    a = np.array([1.0, -1.0, 2.0, -2.0, 3.0, -3.0, 1.0, -1.0, 2.0, -2.0] * 2)
    report = empirical_collision(
        DatedPnL(
            dates=dates(a.size),
            pnl={"a": a, "b": 2.0 * a, "c": -a},
            regimes=REGIMES,
        )
    )
    same = pair(report, "a", "b")
    assert same.rho_calm == pytest.approx(1.0)
    assert same.rho_stress == pytest.approx(1.0)
    assert same.jump == pytest.approx(0.0)

    mirror = pair(report, "a", "c")
    assert mirror.rho_calm == pytest.approx(-1.0)
    assert mirror.rho_stress == pytest.approx(-1.0)
    assert mirror.jump == pytest.approx(0.0)


def test_jump_captures_a_correlation_that_only_appears_in_stress() -> None:
    calm_a = np.array([1.0, -1.0, 1.0, -1.0, 1.0, -1.0, 1.0, -1.0, 1.0, -1.0])
    calm_b = np.array([1.0, 1.0, -1.0, -1.0, 1.0, 1.0, -1.0, -1.0, 1.0, 1.0])
    stress_a = np.array([1.0, -1.0, 2.0, -2.0, 3.0, -3.0, 4.0, -4.0, 5.0, -5.0])
    stress_b = 3.0 * stress_a
    report = empirical_collision(
        DatedPnL(
            dates=dates(20),
            pnl={
                "a": np.concatenate([calm_a, stress_a]),
                "b": np.concatenate([calm_b, stress_b]),
            },
            regimes=REGIMES,
        )
    )
    item = pair(report, "a", "b")
    assert item.rho_calm == pytest.approx(0.0, abs=1e-12)
    assert item.rho_stress == pytest.approx(1.0)
    assert item.jump == pytest.approx(1.0)


def test_report_is_symmetric_and_orders_pairs_by_score() -> None:
    a = np.arange(20, dtype=np.float64)
    b = 2.0 * a
    c = -a
    first = empirical_collision(
        DatedPnL(dates=dates(20), pnl={"a": a, "b": b, "c": c}, regimes=REGIMES)
    )
    second = empirical_collision(
        DatedPnL(dates=dates(20), pnl={"c": c, "b": b, "a": a}, regimes=REGIMES)
    )
    assert [(p.a, p.b, round(p.score, 12)) for p in first.pairs] == [
        (p.a, p.b, round(p.score, 12)) for p in second.pairs
    ]
    scores = [item.score for item in first.pairs]
    assert scores == sorted(scores, reverse=True)
    assert first.pairs[0].score == pytest.approx(1.0)


def test_a_regime_with_fewer_than_three_observations_reports_zero() -> None:
    a = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    b = np.array([2.0, 4.0, 6.0, 8.0, 10.0])
    report = empirical_collision(
        DatedPnL(
            dates=dates(5),
            pnl={"a": a, "b": b},
            regimes=(
                RegimeState.CALM,
                RegimeState.CALM,
                RegimeState.STRESS,
                RegimeState.STRESS,
                RegimeState.STRESS,
            ),
        )
    )
    item = pair(report, "a", "b")
    assert item.rho_calm == 0.0
    assert item.rho_stress == pytest.approx(1.0)


def test_validation_rejects_bad_inputs() -> None:
    good = DatedPnL(
        dates=dates(10),
        pnl={"a": np.arange(10.0), "b": np.arange(10.0)},
        regimes=REGIMES[:10],
    )
    with pytest.raises(ValueError, match="regimes"):
        empirical_collision(DatedPnL(dates=dates(10), pnl=good.pnl, regimes=REGIMES[:9]))
    with pytest.raises(ValueError, match="length"):
        empirical_collision(
            DatedPnL(
                dates=dates(10),
                pnl={"a": np.arange(9.0), "b": np.arange(10.0)},
                regimes=REGIMES[:10],
            )
        )
    with pytest.raises(ValueError, match="two strategies"):
        empirical_collision(
            DatedPnL(dates=dates(10), pnl={"a": np.arange(10.0)}, regimes=REGIMES[:10])
        )
    with pytest.raises(ValueError, match="finite"):
        empirical_collision(
            DatedPnL(
                dates=dates(10),
                pnl={"a": np.array([np.inf] * 10), "b": np.arange(10.0)},
                regimes=REGIMES[:10],
            )
        )
    with pytest.raises(ValueError, match="observations"):
        empirical_collision(
            DatedPnL(
                dates=dates(2),
                pnl={"a": np.array([1.0, 2.0]), "b": np.array([1.0, 2.0])},
                regimes=(RegimeState.CALM, RegimeState.STRESS),
            )
        )
    with pytest.raises(ValueError, match="confidence"):
        empirical_collision(good, confidence=1.0)


def test_seeded_block_intervals_counts_and_overlap_mask() -> None:
    rng = np.random.default_rng(29)
    a = rng.normal(size=120)
    b = 0.5 * a + rng.normal(size=120)
    regimes = (RegimeState.CALM,) * 40 + (RegimeState.NORMAL,) * 40 + (RegimeState.STRESS,) * 40
    active = {"a": [True] * 120, "b": [False] * 10 + [True] * 110}
    sample = DatedPnL(dates(120), {"a": a, "b": b}, regimes, active=active)
    first = empirical_collision(sample, seed=11, n_boot=100)
    second = empirical_collision(sample, seed=11, n_boot=100)
    p = first.pairs[0]
    assert (p.n_calm, p.n_normal, p.n_stress) == (30, 40, 40)
    assert not p.low_confidence
    assert p.rho_calm == pytest.approx(np.corrcoef(a[10:40], b[10:40])[0, 1])
    assert p.rho_calm_ci is not None and p.jump_ci is not None
    assert first == second
    assert p.rho_calm_ci[0] <= p.rho_calm_ci[1]
    assert p.jump_ci[0] >= -2 and p.jump_ci[1] <= 2
    sparse = DatedPnL(
        dates(120),
        {"a": a, "b": b},
        regimes,
        active={"a": [True] * 120, "b": [False] * 30 + [True] * 90},
    )
    assert empirical_collision(sparse, seed=11, n_boot=100).pairs[0].low_confidence
    with pytest.raises(ValueError, match="active"):
        empirical_collision(DatedPnL(dates(120), {"a": a, "b": b}, regimes, active={"a": [True]}))
