"""Replay causality, dated accounting, preview and cache behavior."""

import itertools

import numpy as np

from guardian_risk.context import RiskCache, build_context
from guardian_risk.models import LadderLevel
from guardian_sim.replay import Replay


def test_replay_seeking_and_dated_shocks() -> None:
    replay = Replay(seed=42, k=120)
    assert replay._warm.dates[-1] < replay.path.dates[0]
    assert replay.path.preset.simulated
    first = replay.at(0)
    assert first.snapshot.report.simulated and first.simulated
    replay.clock.seek(15)
    selected = replay.current()
    replay.clock.seek(0)
    assert replay.current().snapshot.report == first.snapshot.report
    assert selected.market.ts > first.market.ts
    replay.finish()
    assert len(replay.daily.pnl["A"]) == len(replay.path)
    assert len(replay.collision.pairs) == 15
    assert replay.ticks[0].snapshot.ladder.level == LadderLevel.GREEN
    for preview in replay.previews():
        assert len(preview.shock_replay) == 3
        assert preview.es_before == replay.peak_exposure_tick.snapshot.report.es95
        for shock in preview.shock_replay:
            day = replay.daily.dates.index(shock.day)
            expected = -sum(replay.daily.pnl[s][day] for s in ("A", "B", "MANUAL"))
            assert np.isclose(shock.loss_without, expected)
            assert np.isclose(
                shock.loss_with, expected - replay.daily.pnl[preview.candidate_id][day]
            )


def test_cache_hits_repeat_and_misses_moved_market() -> None:
    replay = Replay(seed=42, k=60)
    tick = replay.at(0)
    cache = RiskCache()
    args = (tick.book, tick.market, 42)
    first = build_context(*args, scenarios=tick.snapshot.context.scenarios, cache=cache)
    second = build_context(*args, scenarios=tick.snapshot.context.scenarios, cache=cache)
    moved = tick.market.model_copy(
        update={"spot": {**tick.market.spot, "BTC": tick.market.spot["BTC"] * 1.1}}
    )
    third = build_context(tick.book, moved, 42, scenarios=first.scenarios, cache=cache)
    assert first.pnl is second.pnl
    assert cache.hits == 1 and cache.misses == 2
    assert not np.array_equal(first.pnl.values, third.pnl.values)


def test_future_changes_do_not_change_prior_ticks() -> None:
    first = Replay(seed=42, k=60)
    second = Replay(seed=42, k=60)
    second.path.spot["BTC"][10:] *= 2
    second.path.shocks[10:] *= 2
    assert first.at(3).snapshot.report == second.at(3).snapshot.report


def test_mixed_coverage_continuous_exposure_and_tick_mtm() -> None:
    from guardian_sim.strategies import mark

    replay = Replay(seed=42, k=60)
    replay.finish()
    for tick in replay.ticks:
        assert tick.snapshot.context.scenarios.source == "mixed"
        assert tick.snapshot.report.coverage_valid
        assert tick.snapshot.n_scenarios == 127
        positions = list(tick.book) + [p for ps in tick.candidates.values() for p in ps]
        for strategy in ("A", "C", "D", "E"):
            assert any(p.strategy_id == strategy and p.size != 0 for p in positions)
        assert all(
            (p.instrument.expiry - tick.market.ts).total_seconds() / 86400 >= 2.25
            for p in positions
            if p.instrument.expiry
        )
        day = replay.path.dates[tick.index // 4]
        if day.weekday() in (5, 6):
            assert any(p.strategy_id == "B" for p in tick.book)
    a, b = replay.ticks[:2]
    expected = sum(
        p.size
        * p.instrument.multiplier
        * (mark(p.instrument, b.market) - mark(p.instrument, a.market))
        for p in a.book
        if p.strategy_id == "A"
    )
    assert np.isclose(replay.intraday.pnl["A"][0], expected)
    assert len(replay.intraday.dates) == 279
    pair = next(p for p in replay.collision.pairs if (p.a, p.b) == ("A", "B"))
    assert pair.n_calm + pair.n_normal + pair.n_stress < 279


def test_replay_dwell_and_previous_state() -> None:
    replay = Replay(seed=42, k=3000)
    replay.finish()
    transitions = [
        t
        for i, t in enumerate(replay.ticks)
        if i == 0 or t.snapshot.ladder.level != replay.ticks[i - 1].snapshot.ladder.level
    ]
    for a, b in itertools.pairwise(transitions):
        if b.snapshot.ladder.level == LadderLevel.GREEN:
            assert b.index - a.index >= 4


def test_candidates_rank_at_both_points_and_day_counts() -> None:
    replay = Replay(seed=42, k=60)
    replay.finish()
    for tick in (replay.peak_exposure_tick, replay.spike_tick):
        ranked = replay.previews(tick)
        assert {p.candidate_id for p in ranked} == {"C", "D", "E"}
        assert [p.rank for p in ranked] == [1, 2, 3]
        assert all(len(p.shock_replay) == 3 for p in ranked)
    assert len(replay.empirical_days.dates) == len(replay.path)
    for pair in replay.collision.pairs:
        assert pair.n_calm + pair.n_normal + pair.n_stress <= len(replay.path)
        assert pair.low_confidence == (min(pair.n_calm, pair.n_normal, pair.n_stress) < 30)
    assert len(replay.structural.pairs) == 10
