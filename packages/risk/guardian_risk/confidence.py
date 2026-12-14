"""Confidence classification for ES estimates.

Confidence is HIGH when the bootstrap interval is tight relative to the point
estimate, and LOW otherwise. A zero point estimate falls back to an absolute
tolerance so an empty book is not reported as uncertain.
"""

from __future__ import annotations

from dataclasses import dataclass

from guardian_risk.models import ConfidenceLevel
from guardian_risk.tail import ConfidenceInterval


@dataclass(frozen=True)
class ConfidenceAssessment:
    """Confidence level plus the statistic that decided it."""

    level: ConfidenceLevel
    relative_width: float
    tail_size: int
    reason: str


def assess_confidence(
    interval: ConfidenceInterval,
    max_relative_width: float = 0.5,
    absolute_tolerance: float = 1.0,
    min_tail: int = 20,
) -> ConfidenceAssessment:
    """Classify an ES interval as high or low confidence.

    LOW when fewer than ``min_tail`` observations feed the ES estimate, even if
    the interval is narrow. Otherwise relative_width = (upper - lower) / point;
    HIGH when point > 0 and relative_width <= max_relative_width, or when
    point == 0 and the interval width is within absolute_tolerance.
    """
    if max_relative_width <= 0:
        raise ValueError("max_relative_width must be positive")
    if absolute_tolerance < 0:
        raise ValueError("absolute_tolerance must be non-negative")
    if min_tail <= 0:
        raise ValueError("min_tail must be positive")
    if interval.lower > interval.upper:
        raise ValueError("lower bound must not exceed upper bound")
    if interval.point < 0:
        raise ValueError("point estimate must be non-negative")

    width = interval.upper - interval.lower
    if interval.point > 0:
        relative_width = width / interval.point
        high = relative_width <= max_relative_width
    else:
        relative_width = 0.0
        high = width <= absolute_tolerance
    if interval.tail_size < min_tail:
        high = False

    level = ConfidenceLevel.HIGH if high else ConfidenceLevel.LOW
    reason = (
        f"bootstrap width {width:.2f} against ES95 {interval.point:.2f} "
        f"with k={interval.tail_size} tail observations "
        f"({interval.n_boot} resamples)"
    )
    return ConfidenceAssessment(
        level=level,
        relative_width=relative_width,
        tail_size=interval.tail_size,
        reason=reason,
    )


__all__ = ["ConfidenceAssessment", "assess_confidence"]
