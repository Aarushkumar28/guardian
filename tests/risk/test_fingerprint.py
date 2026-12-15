"""Tests for the rules-only strategy fingerprint."""

from __future__ import annotations

import pytest
from fixtures import demo_book, market

from guardian_risk.fingerprint import fingerprint_book, strategy_fingerprint
from guardian_risk.models import Archetype, Instrument, InstrumentKind, Position

WEIGHTS = {
    "s-btc-short-vol": 4.0,
    "s-eth-short-vol": 3.0,
    "s-trend": 2.0,
    "MANUAL": 1.0,
}


def top(fp) -> Archetype:
    return max(fp.probs.items(), key=lambda item: item[1])[0]


def test_short_strangle_fingerprints_as_short_vol() -> None:
    fp = strategy_fingerprint("s-btc-short-vol", demo_book(), market(), WEIGHTS)
    assert top(fp) is Archetype.SHORT_VOL
    assert fp.confidence > 0.5
    assert any("short vega" in factor for factor in fp.top_factors)
    assert any("short gamma" in factor for factor in fp.top_factors)


def test_long_gamma_proxy_fingerprints_as_long_vol() -> None:
    fp = strategy_fingerprint("s-trend", demo_book(), market(), WEIGHTS)
    assert top(fp) is Archetype.LONG_VOL
    assert any("long gamma" in factor for factor in fp.top_factors)
    assert any("long vega" in factor for factor in fp.top_factors)


def test_net_perp_manual_fingerprints_as_directional() -> None:
    fp = strategy_fingerprint("MANUAL", demo_book(), market(), WEIGHTS)
    assert top(fp) is Archetype.DIRECTIONAL
    assert any("net delta" in factor for factor in fp.top_factors)


def test_probabilities_are_a_distribution_and_confidence_is_bounded() -> None:
    for fp in fingerprint_book(demo_book(), market(), WEIGHTS).values():
        assert set(fp.probs) == set(Archetype)
        assert all(0.0 <= prob <= 1.0 for prob in fp.probs.values())
        assert sum(fp.probs.values()) == pytest.approx(1.0)
        assert 0.0 <= fp.confidence <= 1.0
        assert 1 <= len(fp.top_factors) <= 4


def test_book_fingerprint_covers_every_strategy_including_manual() -> None:
    fingerprints = fingerprint_book(demo_book(), market(), WEIGHTS)
    assert set(fingerprints) == {
        "MANUAL",
        "s-btc-short-vol",
        "s-eth-short-vol",
        "s-trend",
    }
    assert all(fp.strategy_id == strategy_id for strategy_id, fp in fingerprints.items())


def test_fingerprint_is_deterministic() -> None:
    first = fingerprint_book(demo_book(), market(), WEIGHTS)
    second = fingerprint_book(demo_book(), market(), WEIGHTS)
    assert {key: value.probs for key, value in first.items()} == {
        key: value.probs for key, value in second.items()
    }


def test_unknown_strategy_raises() -> None:
    with pytest.raises(ValueError, match="no positions"):
        strategy_fingerprint("s-missing", demo_book(), market())


def test_blank_strategy_id_raises() -> None:
    with pytest.raises(ValueError, match="strategy_id"):
        strategy_fingerprint("  ", demo_book(), market())


def test_flat_strategy_is_uniform_with_zero_confidence_not_directional() -> None:
    instrument = Instrument(
        symbol="BTCUSD", underlying="BTC", kind=InstrumentKind.PERP, multiplier=1.0
    )
    flat = [Position(strategy_id="z", instrument=instrument, size=0.0, avg_price=100_000)]
    fp = fingerprint_book(flat, market(), {"z": 100_000})["z"]
    assert max(fp.probs.items(), key=lambda item: item[1])[0] is not Archetype.DIRECTIONAL
    assert all(prob == pytest.approx(1.0 / len(Archetype)) for prob in fp.probs.values())
    assert fp.confidence == 0.0
    assert fp.top_factors == ["flat exposure: no archetype evidence"]
