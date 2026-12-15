"""Registered causal regime labels for simulated returns; no price generation."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from guardian_risk.regime import RegimeState


@dataclass(frozen=True)
class RegimeSeries:
    """Daily labels with annualised EWMA vol and its trailing baseline."""

    labels: tuple[RegimeState, ...]
    vol: NDArray[np.float64]
    baseline: NDArray[np.float64]
    simulated: bool = True


def realised_regimes(returns: NDArray[np.float64], warmup: NDArray[np.float64]) -> RegimeSeries:
    """v[t]^2 = .5*v[t-1]^2 + .5*365*r[t]^2; baseline=median(prior 30 v).

    Fourteen prior days initialize the series. STRESS enters at 2x baseline,
    exits below 1.3x; CALM below .9x; other days NORMAL. All changes dwell 2 days.
    """
    if len(warmup) != 14:
        raise ValueError("regime warm-up must contain 14 days")
    values = np.concatenate((warmup, returns))
    if not np.all(np.isfinite(values)):
        raise ValueError("returns must be finite")
    vols: list[float] = []
    baselines: list[float] = []
    labels: list[RegimeState] = []
    variance = float(values[0] ** 2 * 365)
    state = RegimeState.NORMAL
    changed = -2
    for i, value in enumerate(values):
        variance = 0.5 * variance + 0.5 * float(value**2 * 365)
        vol = float(np.sqrt(variance))
        baseline = float(np.median(vols[-30:])) if vols else vol
        ratio = vol / baseline if baseline > 0 else (float("inf") if vol > 0 else 1.0)
        if (state == RegimeState.STRESS and ratio >= 1.3) or ratio >= 2:
            proposed = RegimeState.STRESS
        elif ratio < 0.9:
            proposed = RegimeState.CALM
        else:
            proposed = RegimeState.NORMAL
        if proposed != state and i - changed >= 2:
            state, changed = proposed, i
        vols.append(vol)
        baselines.append(baseline)
        labels.append(state)
    return RegimeSeries(tuple(labels[14:]), np.asarray(vols[14:]), np.asarray(baselines[14:]))
