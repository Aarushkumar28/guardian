"""Read-only R1 product data, with no replay/control writes."""

from pathlib import Path

from fastapi.testclient import TestClient

from guardian_api.catalog import Catalog
from guardian_api.main import create_app
from guardian_api.settings import Settings
from guardian_sim.market import market_state


def test_prices_metadata_and_decisions_are_read_only(tmp_path: Path) -> None:
    catalog = Catalog(k=120)
    with TestClient(
        create_app(Settings(_env_file=None, GUARDIAN_DB_PATH=tmp_path / "r1.db"), catalog=catalog)
    ) as c:
        before = c.get("/replay").json()
        audit = c.get("/audit").json()
        r = c.get("/prices?symbol=BTC-PERP&start_tick=0&end_tick=7")
        assert r.status_code == 200
        data = r.json()
        assert data["simulated"] and data["step_hours"] == 6
        assert "interpolated between daily values" in data["caption"]
        assert len(data["items"]) == 8
        for i, p in enumerate(data["items"]):
            assert (
                p["price"] == market_state(catalog.replay.path, i // 4, (i % 4 + 1) / 4).spot["BTC"]
            )
            assert p["daily_point"] == (i % 4 == 3)
            assert not {"open", "high", "low", "close"} & p.keys()
        assert c.get("/prices?symbol=UNKNOWN").status_code == 422
        assert c.get("/prices?start_tick=7&end_tick=0").status_code == 422
        assert c.get("/prices?end_tick=999999").status_code == 422
        strategies = c.get("/strategies").json()["items"]
        assert {s["id"] for s in strategies} == {"A", "B", "C", "D", "E", "MANUAL"}
        assert all(s["display_name"] and s["source"] and s["underlying"] for s in strategies)
        assert c.get("/gate/decisions").json()["items"] == []
        assert c.get("/replay").json() == before
        assert c.get("/audit").json() == audit


def test_preflight_http_errors_and_gate_list_do_not_write(tmp_path: Path) -> None:
    catalog = Catalog(k=120)
    with TestClient(
        create_app(Settings(_env_file=None, GUARDIAN_DB_PATH=tmp_path / "http.db"), catalog=catalog)
    ) as c:
        desk = c.app.state.desk
        desk.store.put(
            "gate_decisions",
            "current",
            {"simulated": True, "run_id": desk.state["run_id"], "decision": "veto"},
        )
        desk.store.put(
            "gate_decisions", "old", {"simulated": True, "run_id": "old", "decision": "pass"}
        )
        before = desk.store.connection.total_changes
        assert len(c.get("/gate/decisions").json()["items"]) == 1
        result = c.post("/preflight", json={"symbol": "BTC-PERP", "side": "buy", "size": 0.001})
        assert result.status_code == 200
        assert result.json()["reason_code"] == "low_confidence"
        assert (
            c.post("/preflight", json={"symbol": "BTC-PERP", "side": "buy", "size": 0}).status_code
            == 422
        )
        assert c.get("/prices?start_tick=no").status_code == 422
        assert desk.store.connection.total_changes == before
