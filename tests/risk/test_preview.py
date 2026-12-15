"""Tests for candidate preview."""

from __future__ import annotations

import pytest
from fixtures import demo_book, demo_candidates, demo_scenarios, market

from guardian_risk import snapshot
from guardian_risk.models import Instrument, InstrumentKind, Position
from guardian_risk.preview import preview_candidate, rank_candidates
from guardian_risk.scenarios import deterministic_grid
from guardian_risk.tail import build_pnl_matrix, var_es

WEIGHTS = {
    "s-btc-short-vol": 4.0,
    "s-eth-short-vol": 3.0,
    "s-trend": 2.0,
    "MANUAL": 1.0,
}


def candidate() -> list[Position]:
    btc_perp = Instrument(
        symbol="BTCUSD", underlying="BTC", kind=InstrumentKind.PERP, multiplier=1.0
    )
    return [
        Position(strategy_id="s-new", instrument=btc_perp, size=2.0, avg_price=100_000),
    ]


def test_preview_reports_es_before_and_after() -> None:
    scenarios = deterministic_grid(5)
    result = preview_candidate(
        demo_book(), candidate(), market(), scenarios, candidate_id="s-new", allocation=50_000
    )
    before = var_es(build_pnl_matrix(demo_book(), market(), scenarios).losses(), 0.95).es
    after = var_es(
        build_pnl_matrix(demo_book() + candidate(), market(), scenarios).losses(), 0.95
    ).es
    assert result.es_before == pytest.approx(before)
    assert result.es_after == pytest.approx(after)
    assert result.marginal == pytest.approx(after - before)
    assert result.delta_pct == pytest.approx((after - before) / before)
    assert result.allocation == 50_000
    assert result.simulated is True


def test_preview_collisions_only_involve_the_candidate() -> None:
    result = preview_candidate(
        demo_book(),
        candidate(),
        market(),
        deterministic_grid(5),
        candidate_id="s-new",
        allocation=50_000,
    )
    assert result.collisions
    for pair in result.collisions:
        assert "s-new" in (pair.a, pair.b)
        assert 0.0 <= pair.score <= 1.0
        assert pair.jump == pytest.approx(pair.rho_stress - pair.rho_calm)


def test_empty_candidate_is_neutral() -> None:
    scenarios = deterministic_grid(5)
    result = preview_candidate(
        demo_book(), [], market(), scenarios, candidate_id="s-new", allocation=10_000
    )
    assert result.es_after == pytest.approx(result.es_before)
    assert result.marginal == pytest.approx(0.0)
    assert result.delta_pct == pytest.approx(0.0)
    assert result.collisions == []


def test_preview_is_deterministic() -> None:
    first = preview_candidate(
        demo_book(), candidate(), market(), deterministic_grid(5), "s-new", 10_000
    )
    second = preview_candidate(
        demo_book(), candidate(), market(), deterministic_grid(5), "s-new", 10_000
    )
    assert first.es_after == second.es_after
    assert [(pair.a, pair.b, pair.score) for pair in first.collisions] == [
        (pair.a, pair.b, pair.score) for pair in second.collisions
    ]


def test_candidate_positions_must_carry_the_candidate_id() -> None:
    with pytest.raises(ValueError, match="candidate_id"):
        preview_candidate(
            demo_book(), demo_book(), market(), deterministic_grid(5), "s-new", 10_000
        )


def test_preview_validation() -> None:
    with pytest.raises(ValueError, match="candidate_id"):
        preview_candidate(demo_book(), [], market(), deterministic_grid(5), "  ", 10_000)
    with pytest.raises(ValueError, match="allocation"):
        preview_candidate(demo_book(), [], market(), deterministic_grid(5), "s-new", -1.0)
    with pytest.raises(ValueError, match="confidence"):
        preview_candidate(
            demo_book(), [], market(), deterministic_grid(5), "s-new", 10_000, confidence=1.0
        )


def test_preview_accepts_bootstrap_scenarios() -> None:
    scenarios = demo_scenarios(k=200, seed=5)
    result = preview_candidate(
        demo_book(), candidate(), market(), scenarios, candidate_id="s-new", allocation=50_000
    )
    assert result.es_before > 0
    assert result.es_after >= 0
    assert result.collisions


def test_preview_es_before_equals_snapshot_es95_for_same_inputs() -> None:
    scenarios = demo_scenarios(k=300, seed=11)
    snap = snapshot(demo_book(), market(), seed=11, k=300, scenarios=scenarios)
    empty = preview_candidate(
        demo_book(), [], market(), scenarios, "s-empty", 0.0, base=snap.context
    )
    assert empty.es_before == snap.report.es95
    assert empty.es_after == snap.report.es95
    assert empty.marginal == 0.0
    assert empty.collisions == []


def test_preview_reuses_the_base_pnl_matrix_and_only_reprices_candidate() -> None:
    scenarios = demo_scenarios(k=300, seed=11)
    snap = snapshot(demo_book(), market(), seed=11, k=300, scenarios=scenarios)
    result = preview_candidate(
        demo_book(), candidate(), market(), scenarios, "s-new", 50_000, base=snap.context
    )
    assert result.es_before == snap.report.es95
    rebuilt = var_es(
        build_pnl_matrix(demo_book() + candidate(), market(), scenarios).losses(), 0.95
    ).es
    assert result.es_after == pytest.approx(rebuilt)
    assert result.es_after > result.es_before
    assert snap.report.contributions["MANUAL"] > 0


def test_preview_rejects_a_base_for_a_different_book() -> None:
    scenarios = demo_scenarios(k=100, seed=3)
    snap = snapshot(demo_book(), market(), seed=3, k=100, scenarios=scenarios)
    with pytest.raises(ValueError, match="different book"):
        preview_candidate(
            demo_book()[:-1],
            candidate(),
            market(),
            scenarios,
            "s-new",
            10_000,
            base=snap.context,
        )


def test_preview_rejects_a_base_for_a_different_market() -> None:
    scenarios = demo_scenarios(k=100, seed=3)
    snap = snapshot(demo_book(), market(), seed=3, k=100, scenarios=scenarios)
    moved = market().model_copy(
        update={
            "spot": {"BTC": market().spot["BTC"] * 1.1, "ETH": market().spot["ETH"]},
            "atm_iv": {"BTC": 0.7, "ETH": 0.9},
        }
    )
    with pytest.raises(ValueError, match="different market"):
        preview_candidate(demo_book(), [], moved, scenarios, "s-empty", 0.0, base=snap.context)


def test_preview_rejects_scenarios_that_disagree_with_the_base() -> None:
    scenarios = demo_scenarios(k=100, seed=3)
    snap = snapshot(demo_book(), market(), seed=3, k=100, scenarios=scenarios)
    with pytest.raises(ValueError, match="different scenarios"):
        preview_candidate(
            demo_book(),
            [],
            market(),
            demo_scenarios(k=100, seed=4),
            "s-empty",
            0.0,
            base=snap.context,
        )


def test_rank_candidates_orders_by_change_in_es95() -> None:
    scenarios = demo_scenarios(k=600, seed=11)
    snap = snapshot(demo_book(), market(), seed=11, k=600, scenarios=scenarios)
    ranked = rank_candidates(
        demo_book(),
        demo_candidates(),
        market(),
        11,
        k=600,
        scenarios=scenarios,
        allocation=WEIGHTS,
        base=snap.context,
    )
    assert [result.rank for result in ranked] == [1, 2]
    assert [result.candidate_id for result in ranked] == ["d-trend", "c-btc-seller"]
    assert ranked[0].marginal < 0.0
    assert ranked[1].marginal > 0.0
    assert ranked == sorted(ranked, key=lambda result: result.marginal)
    assert all(result.es_before == snap.report.es95 for result in ranked)
    assert all(result.collisions for result in ranked)


def test_rank_candidates_is_empty_without_candidates() -> None:
    assert rank_candidates(demo_book(), {}, market(), 11, k=100) == []
