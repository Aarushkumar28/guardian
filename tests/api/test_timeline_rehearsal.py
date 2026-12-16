from pathlib import Path

from fastapi.testclient import TestClient

from guardian_api.catalog import Catalog
from guardian_api.experience import Recording
from guardian_api.main import create_app
from guardian_api.paper_storage import STEP
from guardian_api.rehearsal import Rehearsals
from guardian_api.settings import Settings


def test_timeline_is_bounded_isolated_and_reproducible(tmp_path: Path, monkeypatch) -> None:
    # Synthetic fixture exercises only the state machine. Production rejects synthetic input.
    tape = Recording(synthetic=True)
    tape.end = tape.opening + STEP * 120
    monkeypatch.setattr(Rehearsals, "tape", lambda *_: tape)
    settings = Settings(
        _env_file=None,
        GUARDIAN_MARKET_EXPERIENCE=True,
        GUARDIAN_MARKET_DB_PATH=tmp_path / "market.db",
        GUARDIAN_DB_PATH=tmp_path / "desk.db",
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        client.post("/experience/control", json={"action": "pause"}).raise_for_status()
        fit = (
            client.post(
                "/paper-portfolio/marketplace-fit",
                json={
                    "strategy_id": "btc-breakout",
                    "allocated_capital": 2000,
                    "config": {"lookback": 2},
                },
            )
            .raise_for_status()
            .json()
        )
        activated = (
            client.post(
                "/experience/activate",
                json={
                    "strategy_id": "btc-breakout",
                    "capital": 2000,
                    "config": {"lookback": 2},
                    "request_id": "timeline-regression",
                    "snapshot_id": fit["snapshot_id"],
                },
            )
            .raise_for_status()
            .json()
        )
        before = client.get("/experience/market").raise_for_status().json()
        run = client.post("/timeline/start", json={}).raise_for_status().json()
        root = "/timeline/runs/" + run["key"]
        first = client.get(root + "/experience/market").raise_for_status().json()
        assert first["fills"] == first["signals"] == 0
        assert first["instances"][0]["strategy_id"] == activated["strategy_id"]
        assert first["instances"][0]["config"] == activated["config"]
        assert client.get(root + "/delta-demo/account").status_code == 404
        assert (
            client.get(root + "/experience/guardian").raise_for_status().json()["report"]["es95"]
            == 0
        )
        client.post(root + "/control", json={"action": "step"}).raise_for_status()
        assert client.get(root + "/experience/market").json()["as_of"] == first["as_of"] + STEP
        copy = client.post(root + "/rewind", json={}).raise_for_status().json()
        copy_root = "/timeline/runs/" + copy["key"]
        for index in range(120):
            client.post(copy_root + "/control", json={"action": "step"}).raise_for_status()
            if index:
                client.post(root + "/control", json={"action": "step"}).raise_for_status()
        completed = client.get(root + "/experience/market").json()
        repeated = client.get(copy_root + "/experience/market").json()
        assert completed["state"] == repeated["state"] == "completed"
        assert completed["as_of"] == repeated["as_of"] == tape.end
        assert completed["fills"] == repeated["fills"] > 0
        assert completed["account"]["equity"] == repeated["account"]["equity"]
        assert client.post(root + "/control", json={"action": "step"}).status_code == 409
        assert completed["scenario_curve"][-1]["value"] == completed["account"]["equity"]
        assert first["assets"]["BTCUSD"]["raw_candles"][-1]["time"] < first["as_of"]
        child = client.post("/timeline/start", json={"source_run": run["key"]}).raise_for_status()
        inherited = (
            client.get(f"/timeline/runs/{child.json()['key']}/experience/market")
            .raise_for_status()
            .json()
        )
        assert inherited["account"]["positions"] == []
        assert inherited["fills"] == 0
        assert inherited["instances"][0]["config"] == activated["config"]
        assert client.get(root + "/experience/market").json()["state"] == "completed"
        restarted = client.post(root + "/rewind?autoplay=true", json={}).raise_for_status().json()
        restarted_root = "/timeline/runs/" + restarted["key"]
        paused = (
            client.post(restarted_root + "/control", json={"action": "pause"})
            .raise_for_status()
            .json()
        )
        assert paused["state"] == "paused" and paused["speed"] == 1
        for action, expected in (("play", "playing"), ("pause", "paused")):
            response = client.post(restarted_root + "/control", json={"action": action})
            assert response.raise_for_status().json()["state"] == expected
        assert client.get(root + "/experience/market").json()["state"] == "completed"
        assert client.get("/experience/market").json() == before


def test_live_experience_uses_live_ledger_and_exposes_no_replay_controls(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        GUARDIAN_MARKET_EXPERIENCE=True,
        GUARDIAN_LIVE_PAPER_ENABLED=True,
        GUARDIAN_MARKET_DB_PATH=tmp_path / "market.db",
        GUARDIAN_DB_PATH=tmp_path / "desk.db",
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        live = client.get("/live/experience/market").raise_for_status().json()
        replay = client.get("/experience/market").raise_for_status().json()
        assert live["as_of"] == 0 < replay["as_of"]
        assert live["source"] == "delta_india_finalized_traded_candles"
        assert live["account"]["positions"] == []
        guardian = client.get("/live/experience/guardian").raise_for_status().json()
        assert guardian["account"] == live["account"]
        assert guardian["market_as_of"] is None
        assert client.post("/live/experience/control", json={"action": "pause"}).status_code == 404
        assert client.post("/live/experience/reduction/approve", json={}).status_code == 404
