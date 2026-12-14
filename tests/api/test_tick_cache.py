"""Persistent read records do not reprice while delivering replay ticks."""

import json
from pathlib import Path

import pytest

from guardian_api.catalog import Catalog


def test_tick_cache_loads_without_repricing_and_refuses_corruption(
    tmp_path: Path, monkeypatch
) -> None:
    source = Catalog(k=20)
    source.prepare(tmp_path)
    expected = source.tick(100).snapshot.report
    loaded = Catalog(k=20)

    def no_compute(*args, **kwargs):
        raise AssertionError("cached tick must not reprice")

    monkeypatch.setattr(loaded.replay, "at", no_compute)
    loaded.prepare(tmp_path)
    assert loaded.tick(100).snapshot.report == expected
    file = next(tmp_path.glob("*.json"))
    contents = json.loads(file.read_text())
    contents["payload"]["ticks"][0]["index"] = -1
    file.write_text(json.dumps(contents))
    with pytest.raises(ValueError, match="cache"):
        Catalog(k=20).prepare(tmp_path)
