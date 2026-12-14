"""Seeded scenario generation for full-reprice risk.

A scenario is a row of four shocks: dlogS_BTC, dlogS_ETH, dIV_BTC, dIV_ETH.
The deterministic grid forces BTC/ETH correlation to one; the bootstrap samples
replay history; the stress-weighted source over-samples history classified as
stress. Every source accepts an explicit seed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import cast

import numpy as np
from numpy.typing import NDArray

from guardian_risk.regime import RegimeState

FloatArray = NDArray[np.float64]
SHOCK_COLUMNS = ("dlogS_BTC", "dlogS_ETH", "dIV_BTC", "dIV_ETH")
SPOT_SHOCKS = (-0.05, -0.10, -0.20)
IV_SHOCKS = (0.10, 0.20)


@dataclass(frozen=True)
class ScenarioSet:
    """K x 4 shock matrix plus labels, regimes and provenance."""

    shocks: FloatArray
    horizon_days: float
    labels: tuple[str, ...]
    regimes: tuple[RegimeState, ...]
    source: str

    def __post_init__(self) -> None:
        if self.shocks.ndim != 2 or self.shocks.shape[1] != 4:
            raise ValueError("scenario shocks must have shape (K, 4)")
        if self.horizon_days <= 0:
            raise ValueError("horizon_days must be positive")
        if len(self.labels) != self.shocks.shape[0]:
            raise ValueError("labels must match the number of scenarios")
        if len(self.regimes) != self.shocks.shape[0]:
            raise ValueError("regimes must match the number of scenarios")

    def __len__(self) -> int:
        return int(self.shocks.shape[0])


@dataclass(frozen=True)
class ScenarioHistory:
    """Rows of historical shocks, optionally with dates."""

    shocks: FloatArray
    dates: Sequence[date] | None = None

    def __post_init__(self) -> None:
        if self.shocks.ndim != 2 or self.shocks.shape[1] != 4:
            raise ValueError("history shocks must have shape (N, 4)")
        if self.dates is not None and len(self.dates) != self.shocks.shape[0]:
            raise ValueError("dates must match the number of history rows")


def _scale(shocks: FloatArray, horizon_days: float) -> FloatArray:
    """Scale daily shocks by sqrt(horizon) to preserve variance over the horizon."""
    return cast(FloatArray, shocks * np.sqrt(horizon_days))


def deterministic_grid(horizon_days: float) -> ScenarioSet:
    """Base case plus spot -5/-10/-20% crossed with IV +10/+20 vol points.

    BTC and ETH shocks are identical in every row, forcing correlation to one.
    The base row is calm; all shock rows are stress.
    """
    rows: list[list[float]] = [[0.0, 0.0, 0.0, 0.0]]
    labels: list[str] = ["grid_base"]
    regimes: list[RegimeState] = [RegimeState.CALM]
    for spot in SPOT_SHOCKS:
        for iv in IV_SHOCKS:
            rows.append([spot, spot, iv, iv])
            labels.append(f"grid_spot_{spot:+.2f}_iv_{iv:+.2f}")
            regimes.append(RegimeState.STRESS)
    return ScenarioSet(
        shocks=np.asarray(rows, dtype=np.float64),
        horizon_days=horizon_days,
        labels=tuple(labels),
        regimes=tuple(regimes),
        source="deterministic_grid",
    )


def _validate_seed_arguments(k: int, seed: int, horizon_days: float) -> None:
    if k <= 0:
        raise ValueError("k must be positive")
    if horizon_days <= 0:
        raise ValueError("horizon_days must be positive")
    if seed < 0:
        raise ValueError("seed must be non-negative")


def bootstrap_scenarios(
    history: ScenarioHistory,
    k: int,
    seed: int,
    horizon_days: float,
    regimes: Sequence[RegimeState] | None = None,
) -> ScenarioSet:
    """Sample k historical shock rows with replacement using a seeded RNG."""
    _validate_seed_arguments(k, seed, horizon_days)
    count = int(history.shocks.shape[0])
    if count == 0:
        raise ValueError("history must contain at least one row")
    if regimes is not None and len(regimes) != count:
        raise ValueError("regimes must match the number of history rows")
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, count, size=k)
    shocks = _scale(history.shocks[indices], horizon_days)
    labels = tuple(f"bootstrap_{index}" for index in indices)
    scenario_regimes = (
        tuple(regimes[int(index)] for index in indices)
        if regimes is not None
        else (RegimeState.NORMAL,) * k
    )
    return ScenarioSet(
        shocks=shocks,
        horizon_days=horizon_days,
        labels=labels,
        regimes=scenario_regimes,
        source="bootstrap",
    )


def stress_weighted_scenarios(
    history: ScenarioHistory,
    history_regimes: Sequence[RegimeState],
    k: int,
    seed: int,
    horizon_days: float,
    stress_fraction: float = 0.7,
) -> ScenarioSet:
    """Sample stress rows for a target fraction, then fill from all history."""
    _validate_seed_arguments(k, seed, horizon_days)
    if not 0.0 <= stress_fraction <= 1.0:
        raise ValueError("stress_fraction must lie in [0, 1]")
    count = int(history.shocks.shape[0])
    if count == 0:
        raise ValueError("history must contain at least one row")
    if len(history_regimes) != count:
        raise ValueError("regimes must match the number of history rows")
    stress_indices = np.array(
        [index for index, state in enumerate(history_regimes) if state is RegimeState.STRESS],
        dtype=np.int64,
    )
    if stress_indices.size == 0:
        stress_indices = np.arange(count, dtype=np.int64)
    rng = np.random.default_rng(seed)
    stress_target = min(k, round(k * stress_fraction))
    stress_draws = rng.choice(stress_indices, size=stress_target, replace=True)
    fill_draws = rng.integers(0, count, size=k - stress_target)
    indices = np.concatenate([stress_draws, fill_draws])
    order = rng.permutation(k)
    indices = indices[order]
    shocks = _scale(history.shocks[indices], horizon_days)
    labels = tuple(f"stress_weighted_{index}" for index in indices)
    scenario_regimes = tuple(history_regimes[int(index)] for index in indices)
    return ScenarioSet(
        shocks=shocks,
        horizon_days=horizon_days,
        labels=labels,
        regimes=scenario_regimes,
        source="stress_weighted",
    )


def build_scenarios(
    history: ScenarioHistory,
    k_per_source: int,
    seed: int,
    horizon_days: float,
    regimes: Sequence[RegimeState] | None = None,
) -> ScenarioSet:
    """Concatenate the grid, bootstrap and stress-weighted sources."""
    _validate_seed_arguments(k_per_source, seed, horizon_days)
    grid = deterministic_grid(horizon_days)
    bootstrap = bootstrap_scenarios(history, k_per_source, seed, horizon_days, regimes)
    stress = stress_weighted_scenarios(
        history,
        regimes if regimes is not None else [RegimeState.NORMAL] * history.shocks.shape[0],
        k_per_source,
        seed + 1,
        horizon_days,
    )
    shocks = cast(FloatArray, np.concatenate([grid.shocks, bootstrap.shocks, stress.shocks]))
    return ScenarioSet(
        shocks=shocks,
        horizon_days=horizon_days,
        labels=grid.labels + bootstrap.labels + stress.labels,
        regimes=grid.regimes + bootstrap.regimes + stress.regimes,
        source="mixed",
    )


__all__ = [
    "SHOCK_COLUMNS",
    "ScenarioHistory",
    "ScenarioSet",
    "bootstrap_scenarios",
    "build_scenarios",
    "deterministic_grid",
    "stress_weighted_scenarios",
]
