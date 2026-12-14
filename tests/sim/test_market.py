"""Tests for the seeded synthetic market presets."""

from __future__ import annotations

import itertools
from datetime import datetime

import numpy as np
import pytest

from guardian_risk.regime import RegimeState
from guardian_sim.market import PRESETS, generate_market_path, market_state


def mean(values: np.ndarray) -> float:
    return float(np.mean(values))


def corr(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.corrcoef(a, b)[0, 1])


def test_presets_exist_and_are_deterministic() -> None:
    assert set(PRESETS) == {"calm_to_spike", "volmageddon_2018", "covid_march_2020", "long_run"}
    first = generate_market_path("calm_to_spike", 42)
    second = generate_market_path("calm_to_spike", 42)
    assert first.dates == second.dates
    assert first.regimes == second.regimes
    np.testing.assert_array_equal(first.shocks, second.shocks)
    for underlying in ("BTC", "ETH"):
        np.testing.assert_array_equal(first.spot[underlying], second.spot[underlying])
        np.testing.assert_array_equal(first.atm_iv[underlying], second.atm_iv[underlying])
    other = generate_market_path("calm_to_spike", 43)
    assert not np.array_equal(first.spot["BTC"], other.spot["BTC"])


def test_all_presets_have_positive_prices_and_iv() -> None:
    for name in PRESETS:
        path = generate_market_path(name, 7)
        assert len(path.dates) == path.preset.days
        assert any(day.weekday() >= 5 for day in path.dates)
        assert all((b - a).days == 1 for a, b in zip(path.dates, path.dates[1:], strict=False))
        assert np.all(path.spot["BTC"] > 0)
        assert np.all(path.spot["ETH"] > 0)
        assert np.all(path.atm_iv["BTC"] > 0)
        assert np.all(path.atm_iv["ETH"] > 0)
        assert path.shocks.shape == (len(path.dates), 4)
        assert len(path.regimes) == len(path.dates)


def test_calm_to_spike_volatility_jumps_about_three_weeks_in() -> None:
    path = generate_market_path("calm_to_spike", 42)
    assert path.spike_index == 21
    assert path.dates[path.spike_index] == datetime(2026, 1, 26).date()
    calm = mean(path.annual_vol["BTC"][: path.spike_index])
    after = mean(path.annual_vol["BTC"][path.spike_index + 3 :])
    assert after > calm * 1.5
    assert (
        path.annual_vol["BTC"][path.spike_index]
        > path.annual_vol["BTC"][path.spike_index - 1] * 2.0
    )
    assert RegimeState.STRESS in path.regimes[path.spike_index + 3 :]


def test_registered_labels_do_not_change_market_paths() -> None:
    from guardian_sim.market import _generate_market_path

    path = generate_market_path("calm_to_spike", 42)
    original = _generate_market_path("calm_to_spike", 42)
    np.testing.assert_array_equal(path.shocks, original.shocks)
    for underlying in ("BTC", "ETH"):
        np.testing.assert_array_equal(path.spot[underlying], original.spot[underlying])
        np.testing.assert_array_equal(path.atm_iv[underlying], original.atm_iv[underlying])


def test_atm_iv_tracks_vol_and_carries_a_negative_skew() -> None:
    path = generate_market_path("calm_to_spike", 42)
    assert corr(path.atm_iv["BTC"], path.annual_vol["BTC"]) > 0.7
    changes = np.diff(path.atm_iv["BTC"], prepend=path.atm_iv["BTC"][0])
    down = path.returns["BTC"] < 0
    assert mean(changes[down]) > mean(changes[~down])


def test_intraday_states_precede_the_close_and_use_the_same_close_price() -> None:
    path = generate_market_path("calm_to_spike", 42)
    close = market_state(path, 5, 1.0)
    early = market_state(path, 5, 0.25)
    assert early.ts < close.ts
    assert early.spot["BTC"] != close.spot["BTC"]
    assert close.spot["BTC"] == pytest.approx(path.spot["BTC"][5])
    assert close.atm_iv["BTC"] == pytest.approx(path.atm_iv["BTC"][5])


def test_invalid_preset_and_seed_are_rejected() -> None:
    with pytest.raises(ValueError, match="unknown preset"):
        generate_market_path("no-such-preset", 1)
    with pytest.raises(ValueError, match="seed"):
        generate_market_path("calm_to_spike", -1)
    path = generate_market_path("calm_to_spike", 1)
    with pytest.raises(ValueError, match="index"):
        market_state(path, len(path.dates))
    with pytest.raises(ValueError, match="fraction"):
        market_state(path, 0, 1.5)


def test_eth_skew_is_invariant_to_btc_price_scale() -> None:
    from dataclasses import replace

    # Changing only BTC drift must not alter ETH IV or ETH prices.
    base = PRESETS["calm_to_spike"]
    first = generate_market_path(base, 42)
    second = generate_market_path(replace(base, btc_drift=5.0), 42)
    np.testing.assert_array_equal(first.spot["ETH"], second.spot["ETH"])
    np.testing.assert_array_equal(first.atm_iv["ETH"], second.atm_iv["ETH"])


def test_intraday_timestamps_and_market_signatures_are_unique() -> None:
    from guardian_risk.context import market_signature

    path = generate_market_path("calm_to_spike", 42)
    ticks = [market_state(path, i, f) for i in range(3) for f in (0.01, 0.1, 0.25, 0.5, 0.75, 1.0)]
    assert all(a.ts < b.ts for a, b in itertools.pairwise(ticks))
    assert len({market_signature(tick) for tick in ticks}) == len(ticks)


def test_long_run_has_three_separate_stress_episodes() -> None:
    path = generate_market_path("long_run", 42)
    assert len(path) == 150
    episodes = sum(
        regime == RegimeState.STRESS and (i == 0 or path.regimes[i - 1] != RegimeState.STRESS)
        for i, regime in enumerate(path.regimes)
    )
    assert episodes >= 3
