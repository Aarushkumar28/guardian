"""Seed-42 regression tolerances freeze observed results, not desired outcomes."""

import json
from pathlib import Path

import numpy as np

from guardian_risk.ladder import ladder_level
from guardian_sim.replay import Replay


def test_seed42_golden() -> None:
    golden = json.loads(Path("tests/sim/golden_seed42.json").read_text())
    replay = Replay(seed=golden["seed"], k=golden["k"])
    replay.finish()
    tolerance = golden["tolerances"]
    np.testing.assert_allclose(
        [t.snapshot.report.es95 for t in replay.ticks],
        golden["es95"],
        rtol=tolerance["rtol"],
        atol=tolerance["atol"],
    )
    assert [t.snapshot.ladder.level.value for t in replay.ticks] == golden["levels"]
    for pair in replay.collision.pairs:
        expected = golden["collision"][f"{pair.a}/{pair.b}"]
        np.testing.assert_allclose(
            [pair.rho_calm, pair.rho_stress, pair.jump],
            expected,
            rtol=tolerance["rtol"],
            atol=tolerance["atol"],
        )
    for preview in replay.previews():
        expected = golden["previews"][preview.candidate_id]
        np.testing.assert_allclose(
            [preview.es_before, preview.es_after],
            expected,
            rtol=tolerance["rtol"],
            atol=tolerance["atol"],
        )
    for index, tick in enumerate(replay.ticks):
        previous = replay.ticks[index - 1].snapshot.ladder.level if index else None
        assert tick.snapshot.ladder.level == ladder_level(
            tick.snapshot.report.es95 / tick.snapshot.budget,
            previous,
            min_dwell_ticks=4,
            ticks_in_level=index
            - max(
                (
                    j
                    for j in range(index)
                    if j == 0
                    or replay.ticks[j].snapshot.ladder.level
                    != replay.ticks[j - 1].snapshot.ladder.level
                ),
                default=0,
            ),
        )
