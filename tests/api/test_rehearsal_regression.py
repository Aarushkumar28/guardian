"""Freeze the V5.1 recorded rehearsal at the public API boundary."""

from os import environ
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guardian_api.main import create_app
from guardian_api.settings import Settings
from scripts.rehearse_guardian import prepare

pytestmark = pytest.mark.skipif(
    not environ.get("GUARDIAN_RECORDINGS_DIR"),
    reason="requires the private V5.1 Delta rehearsal data",
)


def test_v51_rehearsal_with_live_provider_enabled(tmp_path: Path) -> None:
    root = tmp_path / "rehearsal"
    prepared = prepare(root)
    settings = Settings(
        _env_file=None,
        GUARDIAN_DB_PATH=root / "desk.db",
        GUARDIAN_MARKET_DB_PATH=root / "market.db",
        GUARDIAN_HISTORICAL_PAPER_DB_PATH=root / "paper.db",
        GUARDIAN_MARKET_EXPERIENCE=True,
        GUARDIAN_LIVE_PAPER_ENABLED=True,
    )
    with TestClient(create_app(settings)) as client:
        frame = client.get("/experience/market").raise_for_status().json()
        assert frame["as_of"] == prepared["as_of"] == 1795143900
        sample = client.get("/experience/guardian").raise_for_status().json()
        positions = sample["account"]["positions"]
        assert [p["contracts"] for p in positions] == [40, 40]
        assert sum(p["notional"] for p in positions) == pytest.approx(4964.92)
        pairs = client.get("/experience/relationships").raise_for_status().json()["pairs"]
        assert pairs[0]["value"] == pytest.approx(1)
        assert sample["report"]["es95"] == pytest.approx(363.17, abs=0.01)
        revision = sample["snapshot_id"]
        params = {"revision": revision, "percent": 50}
        quote = client.get("/experience/reduction/quote", params=params).raise_for_status().json()
        assert quote["suggestion"]["after"] == pytest.approx(181.59, abs=0.01)
        shock = {"symbol": "BTCUSD", "kind": "trim", "revision": revision, "percent": 50}
        downside = (
            client.get("/experience/shock", params={**shock, "move": -0.1})
            .raise_for_status()
            .json()
        )
        upside = (
            client.get("/experience/shock", params={**shock, "move": 0.1}).raise_for_status().json()
        )
        assert downside["pnl"] < downside["mitigated_pnl"] < 0
        assert 0 < upside["mitigated_pnl"] < upside["pnl"]
        assert client.get("/experience/guardian").json()["snapshot_id"] == revision
        receipt = (
            client.post(
                "/experience/reduction/approve", json={"snapshot_id": revision, "percent": 50}
            )
            .raise_for_status()
            .json()
        )
        assert [fill["contracts"] for fill in receipt["fills"]] == [20, 20]
        assert receipt["actual_gross"] == pytest.approx(2474.38)
        assert receipt["actual_cost"] == pytest.approx(1.74, abs=0.01)
        after = client.get("/experience/guardian").raise_for_status().json()
        assert receipt["actual_es"] == after["report"]["es95"]
        assert receipt["actual_es"] == pytest.approx(180.99, abs=0.01)
        assert client.get("/experience/reduction/audit").json()["items"] == [receipt]
        library = client.get("/experience/historical-library").raise_for_status().json()
        assert library["simulated"] is True
        assert len({window["start"] for window in library["items"]}) == 6
        assert all(len(window["prices"]) == 288 for window in library["items"])


def test_distinct_rules_generate_overlap_on_recorded_prices(tmp_path: Path) -> None:
    rehearsal = prepare(tmp_path / "distinct", distinct=True)
    assert rehearsal["historical_replay"]
    assert rehearsal["as_of"] == 1795158000
    positions = {p["name"]: p for p in rehearsal["positions"]}
    assert positions.keys() == {"BTC Channel Breakout", "My EMA Bot"}
    assert all(p["instrument"] == "BTCUSD" and p["contracts"] == 40 for p in positions.values())
    assert sum(p["notional"] for p in positions.values()) == pytest.approx(4962)
