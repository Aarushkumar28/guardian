"""API-derived ticks are exactly the frozen source, not invented fixture numbers."""

import json
from pathlib import Path

import pytest

from guardian_api.catalog import Catalog
from guardian_sim.replay import Replay


def test_adapter_matches_frozen_ticks_and_rejects_mismatch(tmp_path: Path) -> None:
    replay = Replay(k=60)
    replay.finish()
    artifact = {
        "simulated": True,
        "preset": "calm_to_spike",
        "seed": 42,
        "k": 60,
        "ticks": [
            {"es95": t.snapshot.report.es95, "level": t.snapshot.ladder.level.value}
            for t in replay.ticks
        ],
    }
    path = tmp_path / "replay.json"
    path.write_text(json.dumps(artifact))
    catalog = Catalog(artifact_path=path)
    for i, tick in enumerate(replay.ticks):
        assert catalog.tick(i).snapshot.report == tick.snapshot.report
    for key in ("C", "D", "E"):
        preview = catalog.preview(23, key)
        assert preview["es_before"] == catalog.tick(23).snapshot.report.es95
        assert len(preview["shock_replay"]) == 3
    artifact["ticks"][0]["es95"] += 1
    path.write_text(json.dumps(artifact))
    with pytest.raises(ValueError, match="match"):
        Catalog(artifact_path=path).tick(0)
