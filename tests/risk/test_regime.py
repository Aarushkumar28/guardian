"""Tests for the rule-based regime detector and its interface."""

from __future__ import annotations

from guardian_risk.regime import (
    RegimeObservation,
    RegimeState,
    RuleBasedRegime,
    classify_series,
)


def observation(realised_vol: float, iv_change: float, iv_level: float = 0.5) -> RegimeObservation:
    return RegimeObservation(realised_vol=realised_vol, iv_level=iv_level, iv_change=iv_change)


def test_initial_classification_uses_entry_thresholds() -> None:
    detector = RuleBasedRegime()
    assert detector.classify(observation(0.20, 0.005)) is RegimeState.CALM
    assert detector.classify(observation(0.50, 0.01)) is RegimeState.NORMAL
    assert detector.classify(observation(0.75, 0.0)) is RegimeState.STRESS
    assert detector.classify(observation(0.40, 0.04)) is RegimeState.STRESS
    assert detector.classify(observation(0.40, -0.04)) is RegimeState.STRESS


def test_stress_hysteresis_holds_until_exit_thresholds() -> None:
    detector = RuleBasedRegime()
    assert (
        detector.classify(observation(0.65, 0.01), previous=RegimeState.STRESS)
        is RegimeState.STRESS
    )
    assert (
        detector.classify(observation(0.50, 0.025), previous=RegimeState.STRESS)
        is RegimeState.STRESS
    )
    assert (
        detector.classify(observation(0.50, 0.01), previous=RegimeState.STRESS)
        is RegimeState.NORMAL
    )


def test_calm_hysteresis_holds_until_exit_thresholds() -> None:
    detector = RuleBasedRegime()
    assert detector.classify(observation(0.44, 0.02), previous=RegimeState.CALM) is RegimeState.CALM
    assert (
        detector.classify(observation(0.30, 0.024), previous=RegimeState.CALM) is RegimeState.CALM
    )
    assert (
        detector.classify(observation(0.46, 0.01), previous=RegimeState.CALM) is RegimeState.NORMAL
    )
    assert (
        detector.classify(observation(0.30, 0.03), previous=RegimeState.CALM) is RegimeState.NORMAL
    )


def test_calm_entry_requires_both_low_vol_and_low_iv_change() -> None:
    detector = RuleBasedRegime()
    assert detector.classify(observation(0.20, 0.02)) is RegimeState.NORMAL
    assert detector.classify(observation(0.40, 0.005)) is RegimeState.NORMAL


def test_normal_state_returns_to_stress_or_calm_immediately() -> None:
    detector = RuleBasedRegime()
    assert (
        detector.classify(observation(0.30, 0.01), previous=RegimeState.NORMAL) is RegimeState.CALM
    )
    assert (
        detector.classify(observation(0.30, 0.03), previous=RegimeState.NORMAL)
        is RegimeState.STRESS
    )
    assert (
        detector.classify(observation(0.50, 0.01), previous=RegimeState.NORMAL)
        is RegimeState.NORMAL
    )


def test_series_applies_hysteresis_sequentially() -> None:
    series = [
        observation(0.20, 0.0),
        observation(0.65, 0.0),
        observation(0.62, 0.0),
        observation(0.55, 0.0),
        observation(0.40, 0.0),
        observation(0.30, 0.0),
    ]
    states = classify_series(RuleBasedRegime(), series)
    assert states == [
        RegimeState.CALM,
        RegimeState.NORMAL,
        RegimeState.NORMAL,
        RegimeState.NORMAL,
        RegimeState.NORMAL,
        RegimeState.CALM,
    ]


def test_series_stays_stress_through_buffer_zone() -> None:
    series = [observation(0.80, 0.0), observation(0.65, 0.0), observation(0.58, 0.0)]
    states = classify_series(RuleBasedRegime(), series)
    assert states == [RegimeState.STRESS, RegimeState.STRESS, RegimeState.NORMAL]


def test_custom_thresholds_are_honoured() -> None:
    detector = RuleBasedRegime(stress_enter_vol=0.50, stress_exit_vol=0.40)
    assert detector.classify(observation(0.55, 0.0)) is RegimeState.STRESS
    assert (
        detector.classify(observation(0.45, 0.0), previous=RegimeState.STRESS) is RegimeState.STRESS
    )


def test_empty_series_is_empty() -> None:
    assert classify_series(RuleBasedRegime(), []) == []
