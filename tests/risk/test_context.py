"""Tests for the shared risk context and the explicit P&L cache."""

from __future__ import annotations

import numpy as np
import pytest
from fixtures import demo_book, demo_scenarios, market

from guardian_risk.context import (
    RiskCache,
    book_signature,
    build_context,
    market_signature,
    scenario_signature,
)


def test_context_is_reproducible_and_scenarios_match_an_explicit_set() -> None:
    scenarios = demo_scenarios(k=200, seed=11)
    first = build_context(demo_book(), market(), 11, scenarios=scenarios)
    second = build_context(demo_book(), market(), 11, scenarios=scenarios)
    assert first.cache_key == second.cache_key
    np.testing.assert_array_equal(first.pnl.values, second.pnl.values)
    assert first.es().es == second.es().es


def test_cache_reuses_the_base_pnl_matrix() -> None:
    cache = RiskCache(max_entries=2)
    scenarios = demo_scenarios(k=100, seed=4)
    first = build_context(demo_book(), market(), 4, scenarios=scenarios, cache=cache)
    second = build_context(demo_book(), market(), 4, scenarios=scenarios, cache=cache)
    assert first.pnl is second.pnl
    assert cache.hits == 1
    assert cache.misses == 1
    assert len(cache) == 1


def test_cache_key_changes_with_seed_and_book() -> None:
    cache = RiskCache()
    build_context(demo_book(), market(), 1, scenarios=demo_scenarios(k=100, seed=1), cache=cache)
    build_context(demo_book(), market(), 2, scenarios=demo_scenarios(k=100, seed=2), cache=cache)
    build_context(
        demo_book()[:-1], market(), 1, scenarios=demo_scenarios(k=100, seed=1), cache=cache
    )
    assert cache.misses == 3
    assert len(cache) == 3


def test_cache_evicts_the_oldest_entry() -> None:
    cache = RiskCache(max_entries=2)
    for seed in (1, 2, 3):
        build_context(
            demo_book(), market(), seed, scenarios=demo_scenarios(k=50, seed=seed), cache=cache
        )
    assert len(cache) == 2
    cache.clear()
    assert len(cache) == 0
    assert cache.hits == 0
    assert cache.misses == 0


def test_cache_validates_max_entries() -> None:
    with pytest.raises(ValueError, match="max_entries"):
        RiskCache(max_entries=0)


def test_book_signature_is_order_independent() -> None:
    book = demo_book()
    assert book_signature(book) == book_signature(list(reversed(book)))


def test_market_signature_changes_with_spot_iv_and_rate() -> None:
    base = market()
    variants = (
        base.model_copy(update={"spot": {**base.spot, "BTC": base.spot["BTC"] + 1.0}}),
        base.model_copy(update={"atm_iv": {**base.atm_iv, "BTC": base.atm_iv["BTC"] + 0.01}}),
        base.model_copy(update={"rate": base.rate + 0.001}),
    )
    signature = market_signature(base)
    assert all(market_signature(variant) != signature for variant in variants)


def test_cache_key_changes_when_only_the_market_changes() -> None:
    cache = RiskCache()
    scenarios = demo_scenarios(k=100, seed=3)
    base = market()
    moved = base.model_copy(update={"spot": {**base.spot, "BTC": base.spot["BTC"] * 1.1}})
    first = build_context(demo_book(), base, 3, scenarios=scenarios, cache=cache)
    second = build_context(demo_book(), moved, 3, scenarios=scenarios, cache=cache)
    assert first.cache_key != second.cache_key
    assert first.pnl is not second.pnl
    assert first.es().es != second.es().es
    assert cache.hits == 0
    assert cache.misses == 2


def test_scenario_signature_changes_with_seed() -> None:
    assert scenario_signature(demo_scenarios(k=50, seed=1)) != scenario_signature(
        demo_scenarios(k=50, seed=2)
    )


def test_with_empty_candidate_returns_the_base_matrix() -> None:
    context = build_context(demo_book(), market(), 1, scenarios=demo_scenarios(k=50, seed=1))
    assert context.with_candidate([]) is context.pnl
