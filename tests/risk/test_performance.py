"""Performance smoke tests for the interactive checkpoint path.

Thresholds are deliberately loose (several times the measured target) so they
catch a regression to per-scenario Python repricing without making CI flaky.
Measured on the development machine at K=3000, seed 11: snapshot ~50 ms and a
cached preview ~8 ms.
"""

from __future__ import annotations

import time

import pytest
from fixtures import demo_book, demo_scenarios, market

from guardian_risk import snapshot
from guardian_risk.context import RiskCache
from guardian_risk.models import Instrument, InstrumentKind, Position
from guardian_risk.preview import preview_candidate

SNAPSHOT_LIMIT_SECONDS = 2.0
PREVIEW_LIMIT_SECONDS = 0.5


def candidate() -> list[Position]:
    instrument = Instrument(
        symbol="BTCUSD", underlying="BTC", kind=InstrumentKind.PERP, multiplier=1.0
    )
    return [Position(strategy_id="s-perf", instrument=instrument, size=2.0, avg_price=100_000)]


def test_snapshot_at_3000_scenarios_is_under_two_seconds() -> None:
    scenarios = demo_scenarios(k=3_000, seed=11)
    start = time.perf_counter()
    snapshot(demo_book(), market(), seed=11, k=3_000, scenarios=scenarios)
    elapsed = time.perf_counter() - start
    assert elapsed < SNAPSHOT_LIMIT_SECONDS, f"snapshot took {elapsed:.2f}s"


def test_cached_preview_at_3000_scenarios_is_under_half_a_second() -> None:
    scenarios = demo_scenarios(k=3_000, seed=11)
    cache = RiskCache()
    preview_candidate(
        demo_book(),
        candidate(),
        market(),
        scenarios,
        "s-perf",
        100_000,
        cache=cache,
    )
    start = time.perf_counter()
    result = preview_candidate(
        demo_book(),
        candidate(),
        market(),
        scenarios,
        "s-perf",
        100_000,
        cache=cache,
    )
    elapsed = time.perf_counter() - start
    assert cache.hits >= 1
    assert result.es_before > 0
    assert elapsed < PREVIEW_LIMIT_SECONDS, f"preview took {elapsed:.2f}s"


def test_preview_without_a_base_still_agrees_with_snapshot() -> None:
    scenarios = demo_scenarios(k=300, seed=11)
    snap = snapshot(demo_book(), market(), seed=11, k=300, scenarios=scenarios)
    result = preview_candidate(demo_book(), candidate(), market(), scenarios, "s-perf", 100_000)
    assert result.es_before == snap.report.es95
    assert result.marginal == pytest.approx(result.es_after - result.es_before)
