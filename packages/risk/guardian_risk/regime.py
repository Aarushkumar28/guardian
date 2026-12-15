"""Regime detection behind a single interface.

The default detector is a transparent rule-based classifier with hysteresis:
classic threshold crossings ("calm"/"stress") use an entry threshold, and a
state is only left after crossing a looser exit threshold. A GaussianMixture
detector can implement the same ``RegimeDetector`` protocol later without
changing callers.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class RegimeState(StrEnum):
    CALM = "calm"
    NORMAL = "normal"
    STRESS = "stress"


@dataclass(frozen=True)
class RegimeObservation:
    """Features used to classify one point in time."""

    realised_vol: float
    iv_level: float
    iv_change: float


class RegimeDetector(Protocol):
    def classify(
        self,
        observation: RegimeObservation,
        previous: RegimeState | None = None,
    ) -> RegimeState:
        """Classify one observation, optionally with the previous state."""
        ...


@dataclass(frozen=True)
class RuleBasedRegime:
    """Threshold regime detector with asymmetric entry/exit bands.

    Entry:  stress if rv >= 0.70 or |iv_change| >= 0.030;
            calm if rv <= 0.35 and |iv_change| <= 0.015.
    Exit:   stress persists while rv >= 0.60 or |iv_change| >= 0.020;
            calm persists while rv <= 0.45 and |iv_change| <= 0.025.
    Between the entry and exit bands the state is normal unless it was already
    calm or stress, which gives the detector its hysteresis.
    """

    calm_enter_vol: float = 0.35
    calm_exit_vol: float = 0.45
    stress_enter_vol: float = 0.70
    stress_exit_vol: float = 0.60
    calm_enter_iv_change: float = 0.015
    calm_exit_iv_change: float = 0.025
    stress_enter_iv_change: float = 0.030
    stress_exit_iv_change: float = 0.020

    def classify(
        self,
        observation: RegimeObservation,
        previous: RegimeState | None = None,
    ) -> RegimeState:
        realised_vol = observation.realised_vol
        iv_change = abs(observation.iv_change)

        if previous is RegimeState.STRESS:
            if realised_vol >= self.stress_exit_vol or iv_change >= self.stress_exit_iv_change:
                return RegimeState.STRESS
            return RegimeState.NORMAL
        if previous is RegimeState.CALM:
            if realised_vol <= self.calm_exit_vol and iv_change <= self.calm_exit_iv_change:
                return RegimeState.CALM
            return RegimeState.NORMAL

        if realised_vol >= self.stress_enter_vol or iv_change >= self.stress_enter_iv_change:
            return RegimeState.STRESS
        if realised_vol <= self.calm_enter_vol and iv_change <= self.calm_enter_iv_change:
            return RegimeState.CALM
        return RegimeState.NORMAL


def classify_series(
    detector: RegimeDetector,
    observations: Sequence[RegimeObservation],
) -> list[RegimeState]:
    """Classify a sequence in order, feeding each state back as the previous one."""
    states: list[RegimeState] = []
    previous: RegimeState | None = None
    for observation in observations:
        state = detector.classify(observation, previous)
        states.append(state)
        previous = state
    return states


__all__ = [
    "RegimeDetector",
    "RegimeObservation",
    "RegimeState",
    "RuleBasedRegime",
    "classify_series",
]
