"""Scenario coverage diagnostics; no change to empirical ES or its zero floor."""

from dataclasses import dataclass

import numpy as np

from guardian_risk.regime import RegimeState
from guardian_risk.scenarios import ScenarioSet, deterministic_grid


@dataclass(frozen=True)
class ScenarioCoverage:
    """Counts of scenario regimes and stress coverage provenance."""

    n_calm: int
    n_normal: int
    n_stress: int
    grid_included: bool
    valid: bool
    note: str
    simulated: bool = True


def scenario_coverage(scenarios: ScenarioSet) -> ScenarioCoverage:
    """valid = n_stress / n >= 0.05 OR all deterministic grid rows are present."""
    grid = deterministic_grid(scenarios.horizon_days)
    included = all(
        any(
            label == expected and np.array_equal(shock, row)
            for label, shock in zip(scenarios.labels, scenarios.shocks, strict=True)
        )
        for expected, row in zip(grid.labels, grid.shocks, strict=True)
    )
    calm = sum(r == RegimeState.CALM for r in scenarios.regimes)
    normal = sum(r == RegimeState.NORMAL for r in scenarios.regimes)
    stress = sum(r == RegimeState.STRESS for r in scenarios.regimes)
    valid = included or (len(scenarios) > 0 and stress * 20 >= len(scenarios))
    note = "stress coverage valid" if valid else "insufficient stress coverage"
    return ScenarioCoverage(calm, normal, stress, included, valid, note)
