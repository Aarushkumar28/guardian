"""Opt-in full-size P2 artifact equality gate; keep it out of ordinary test loops."""

import os
from pathlib import Path

import pytest

from guardian_api.catalog import Catalog


@pytest.mark.skipif(
    not os.environ.get("GUARDIAN_FROZEN_ARTIFACT_DIR"),
    reason="opt-in canonical artifact acceptance",
)
@pytest.mark.parametrize("name", ["demo", "long"])
def test_all_frozen_ticks_at_full_scenario_count(name: str) -> None:
    source = Path(os.environ["GUARDIAN_FROZEN_ARTIFACT_DIR"]) / f"guardian-p2-final-{name}.json"
    catalog = Catalog(artifact_path=source)
    assert catalog.replay.k == 3000
    for index in range(catalog.replay.clock.length):
        tick = catalog.tick(index)  # Refuses every ES95 or ladder discrepancy.
        assert tick.snapshot.n_scenarios == 6007
