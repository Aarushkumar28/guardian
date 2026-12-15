"""Coverage metadata must never change risk numbers or legacy checkpoint."""

import numpy as np
from fixtures import demo_book, demo_candidates, demo_scenarios, market

from guardian_risk import rank_candidates, snapshot
from guardian_risk.regime import RegimeState
from guardian_risk.scenarios import ScenarioSet, deterministic_grid


def test_p1_checkpoint_exact() -> None:
    result = snapshot(demo_book(), market(), 11, scenarios=demo_scenarios())
    assert result.report.es95 == 12538.743697680819
    ranked = rank_candidates(demo_book(), demo_candidates(), market(), 11, base=result.context)
    assert [(p.rank, p.candidate_id, p.delta_pct) for p in ranked] == [
        (1, "d-trend", -0.15312055358486534),
        (2, "c-btc-seller", 0.465252061363011),
    ]


def test_coverage_counts_grid_and_invalid_explanation() -> None:
    from guardian_risk.coverage import scenario_coverage

    grid = deterministic_grid(2)
    assert scenario_coverage(grid).valid
    quiet = ScenarioSet(
        np.zeros((100, 4)),
        2,
        tuple(str(i) for i in range(100)),
        (RegimeState.CALM,) * 100,
        "bootstrap",
    )
    coverage = scenario_coverage(quiet)
    assert coverage.n_calm == 100 and coverage.n_stress == 0 and not coverage.valid
    result = snapshot(demo_book(), market(), 11, scenarios=quiet)
    assert not result.report.coverage_valid
    assert not result.ladder.coverage_valid
    assert "insufficient stress coverage" in result.ladder.reason
    assert "insufficient stress coverage" in result.report.coverage_note
    enough = ScenarioSet(
        quiet.shocks,
        2,
        quiet.labels,
        (RegimeState.STRESS,) * 5 + (RegimeState.CALM,) * 95,
        "bootstrap",
    )
    assert scenario_coverage(enough).valid
