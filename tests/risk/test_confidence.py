"""Tests for confidence classification of ES estimates."""

from __future__ import annotations

import pytest

from guardian_risk.confidence import ConfidenceAssessment, assess_confidence
from guardian_risk.models import ConfidenceLevel
from guardian_risk.tail import ConfidenceInterval


def interval(point: float, lower: float, upper: float, tail_size: int = 100) -> ConfidenceInterval:
    return ConfidenceInterval(
        point=point, lower=lower, upper=upper, n_boot=500, tail_size=tail_size
    )


def test_narrow_interval_is_high_confidence() -> None:
    assessment = assess_confidence(interval(10_000, 9_500, 10_500))
    assert isinstance(assessment, ConfidenceAssessment)
    assert assessment.level is ConfidenceLevel.HIGH
    assert assessment.relative_width == pytest.approx(0.1)
    assert assessment.reason


def test_wide_interval_is_low_confidence() -> None:
    assessment = assess_confidence(interval(10_000, 4_000, 16_000))
    assert assessment.level is ConfidenceLevel.LOW
    assert assessment.relative_width == pytest.approx(1.2)


def test_custom_threshold_is_honoured() -> None:
    assert (
        assess_confidence(interval(10_000, 9_000, 11_000), max_relative_width=0.19).level
        is ConfidenceLevel.LOW
    )
    assert (
        assess_confidence(interval(10_000, 9_000, 11_000), max_relative_width=0.2).level
        is ConfidenceLevel.HIGH
    )
    assert (
        assess_confidence(interval(10_000, 9_000, 11_000), max_relative_width=0.3).level
        is ConfidenceLevel.HIGH
    )


def test_zero_es_uses_absolute_width() -> None:
    assert (
        assess_confidence(interval(0.0, 0.0, 0.0), absolute_tolerance=1.0).level
        is ConfidenceLevel.HIGH
    )
    assert (
        assess_confidence(interval(0.0, 0.0, 50.0), absolute_tolerance=1.0).level
        is ConfidenceLevel.LOW
    )


def test_small_tail_is_low_confidence_even_when_narrow() -> None:
    assessment = assess_confidence(interval(10_000, 10_000, 10_000, tail_size=19))
    assert assessment.level is ConfidenceLevel.LOW
    assert assessment.tail_size == 19
    assert "19" in assessment.reason


def test_tail_at_threshold_is_high_confidence() -> None:
    assessment = assess_confidence(interval(10_000, 10_000, 10_000, tail_size=20))
    assert assessment.level is ConfidenceLevel.HIGH
    assert assessment.tail_size == 20


def test_custom_min_tail_is_honoured() -> None:
    assessment = assess_confidence(interval(10_000, 9_900, 10_100, tail_size=30), min_tail=40)
    assert assessment.level is ConfidenceLevel.LOW


def test_validation() -> None:
    with pytest.raises(ValueError, match="max_relative_width"):
        assess_confidence(interval(1.0, 1.0, 1.0), max_relative_width=0)
    with pytest.raises(ValueError, match="absolute_tolerance"):
        assess_confidence(interval(0.0, 0.0, 0.0), absolute_tolerance=-1)
    with pytest.raises(ValueError, match="min_tail"):
        assess_confidence(interval(1.0, 1.0, 1.0), min_tail=0)
    with pytest.raises(ValueError, match="lower"):
        assess_confidence(interval(10.0, 12.0, 8.0))
    with pytest.raises(ValueError, match="point"):
        assess_confidence(interval(-10.0, -10.0, 0.0))
