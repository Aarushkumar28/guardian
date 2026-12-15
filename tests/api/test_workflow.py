"""P3 end-to-end replay, safety, authenticated Gate and durable events."""

import hashlib
import hmac
import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from guardian_api.catalog import Catalog
from guardian_api.main import create_app
from guardian_api.settings import Settings


def client_at(tmp_path: Path) -> TestClient:
    settings = Settings(
        _env_file=None,
        GUARDIAN_DB_PATH=tmp_path / "api.db",
        GUARDIAN_GATE_SECRET="test-only-secret",
        GUARDIAN_OPTION_LOT_STEP="0.001",
    )
    return TestClient(create_app(settings, catalog=Catalog(k=120)))


def test_read_replay_preview_and_stream(tmp_path: Path) -> None:
    with client_at(tmp_path) as c:
        assert c.get("/portfolio").status_code == 200
        c.post("/replay/seek", json={"tick_index": 23}).raise_for_status()
        book = c.get("/portfolio").json()
        assert any(s["is_manual"] for s in book["strategies"])
        for candidate in ("c", "d", "e"):
            p = c.post("/preview", json={"candidate_id": candidate}).json()
            assert p["es_before"] == book["book"]["es95"]
            assert p["model_limitation"] == (candidate == "d")
        assert (
            c.post("/preview", json={"candidate_id": "c", "allocation_usd": 1}).status_code == 422
        )
        collisions = c.get("/collisions").json()
        assert collisions["simulated"]
        assert sum(collisions["source_history_days"].values()) > 0
        assert all(p["rho_calm_ci"] is None for p in collisions["structural"])
        with c.websocket_connect("/stream") as ws:
            assert ws.receive_json()["type"] == "hello"
        assert c.get("/audit/verify").json()["valid"]


def test_proposal_execution_idempotency_and_kill(tmp_path: Path) -> None:
    with client_at(tmp_path) as c:
        # Directly evaluate every frozen tick until the controller has a scale proposal.
        for i in range(280):
            c.post("/replay/seek", json={"tick_index": i}).raise_for_status()
            proposals = c.get("/interventions").json()["items"]
            scale = next(
                (p for p in proposals if p["kind"] == "scale" and p["status"] == "proposed"), None
            )
            if scale:
                break
        assert scale is not None
        pid = scale["id"]
        raw, headers = signed(
            {"signal_id": "red_signal_001", "symbol": "BTC-PERP", "side": "buy", "size": 0.001}
        )
        red_gate = c.post("/gate/tradingview/A", content=raw, headers=headers)
        assert red_gate.json()["reason_code"] == "state_red"
        c.post("/kill", json={"reason": "test"}).raise_for_status()
        assert c.post(f"/interventions/{pid}/approve", json={}).status_code == 409
        c.post("/unkill", json={}).raise_for_status()
        first = c.post(f"/interventions/{pid}/approve", json={})
        assert first.status_code == 200, first.text
        assert first.json()["after_action"]["strategies"]
        assert all(
            "utilisation" in u and "level" in u for u in first.json()["after_action"]["strategies"]
        )
        again = c.post(f"/interventions/{pid}/approve", json={})
        assert again.status_code == 200
        assert again.headers["Idempotent-Replay"] == "true"
        orders = c.get("/orders").json()["items"]
        assert orders and all(o["reduce_only"] and o["strategy_id"] != "MANUAL" for o in orders)
        assert all(o["reconciled"] for o in orders)
        assert c.get("/audit/verify").json()["valid"]


def signed(body: dict) -> tuple[bytes, dict[str, str]]:
    raw = json.dumps(body, separators=(",", ":")).encode()
    stamp = str(int(time.time()))
    signature = hmac.new(
        b"test-only-secret", stamp.encode() + b"." + raw, hashlib.sha256
    ).hexdigest()
    return raw, {
        "X-Guardian-Timestamp": stamp,
        "X-Guardian-Signature": signature,
        "Content-Type": "application/json",
    }


def test_gate_auth_dedup_conflicts_reduce_only_and_kill(tmp_path: Path) -> None:
    with client_at(tmp_path) as c:
        payload = {"signal_id": "signal_0001", "symbol": "BTC-PERP", "side": "buy", "size": 0.001}
        raw, headers = signed(payload)
        assert c.post("/gate/tradingview/A", content=raw).status_code == 401
        first = c.post("/gate/tradingview/A", content=raw, headers=headers)
        assert first.status_code == 200
        second = c.post("/gate/tradingview/A", content=raw, headers=headers)
        assert second.json()["gate_decision_id"] == first.json()["gate_decision_id"]
        assert second.headers["Idempotent-Replay"] == "true"
        raw, headers = signed({**payload, "size": 0.002})
        assert c.post("/gate/tradingview/A", content=raw, headers=headers).status_code == 409
        raw, headers = signed({**payload, "signal_id": "signal_0002", "reduce_only": True})
        assert c.post("/gate/tradingview/A", content=raw, headers=headers).status_code == 422
        c.post("/kill", json={"reason": "test"})
        raw, headers = signed({**payload, "signal_id": "signal_0003"})
        assert (
            c.post("/gate/tradingview/A", content=raw, headers=headers).json()["reason_code"]
            == "kill_switch"
        )
        assert c.get("/orders").json()["items"] == []
        assert c.get("/audit/verify").json()["valid"]


def test_kill_persists_reset_clears_active_run_and_stream_resumes(tmp_path: Path) -> None:
    with client_at(tmp_path) as c:
        c.post("/replay/seek", json={"tick_index": 3}).raise_for_status()
        c.post("/kill", json={"reason": "persist"}).raise_for_status()
        seq = c.app.state.desk.store.events(0)[-1]["seq"]
        c.post("/unkill", json={}).raise_for_status()
        with c.websocket_connect(f"/stream?after_seq={seq}") as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"
            assert hello["seq"] == seq
            event = ws.receive_json()
            assert event["seq"] == seq + 1
            remaining = c.app.state.desk.store.events(seq)
            received = [event["seq"]]
            for _ in remaining[1:]:
                received.append(ws.receive_json()["seq"])
            assert received == list(range(seq + 1, seq + 1 + len(remaining)))
        c.post("/kill", json={"reason": "persist"}).raise_for_status()
    with client_at(tmp_path) as c:
        assert c.get("/settings").json()["kill_switch"]
        old = c.get("/replay").json()["run_id"]
        c.post("/replay/reset", json={}).raise_for_status()
        assert c.get("/replay").json()["run_id"] != old
        assert c.get("/settings").json()["kill_switch"]
        assert c.get("/audit/verify").json()["valid"]


def test_gate_rejects_stale_large_and_unauthorized_auto(
    tmp_path: Path,
) -> None:
    with client_at(tmp_path) as c:
        assert c.put("/settings", json={"enforcement_mode": "auto"}).status_code == 422
        assert c.post("/gate/tradingview/A", content=b"x" * 8193).status_code == 422
        raw, headers = signed(
            {"signal_id": "signal_0004", "symbol": "BTC-PERP", "side": "buy", "size": 0.001}
        )
        headers["X-Guardian-Timestamp"] = "0"
        assert c.post("/gate/tradingview/A", content=raw, headers=headers).status_code == 401


def test_manual_review_and_duplicate_approval_safety(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    with client_at(tmp_path) as c:
        desk = c.app.state.desk
        manual = {
            "simulated": True,
            "id": "manual-test",
            "run_id": desk.state["run_id"],
            "kind": "manual_review",
            "strategy_id": "MANUAL",
            "status": "proposed",
        }
        desk.store.put("interventions", manual["id"], manual)
        assert c.post("/interventions/manual-test/approve", json={}).status_code == 422
        assert c.post("/interventions/manual-test/reject", json={}).json()["status"] == "dismissed"
        scale = None
        for i in range(280):
            c.post("/replay/seek", json={"tick_index": i}).raise_for_status()
            scale = next(
                (
                    p
                    for p in c.get("/interventions").json()["items"]
                    if p["kind"] == "scale" and p["status"] == "proposed"
                ),
                None,
            )
            if scale:
                break
        assert scale
        url = f"/interventions/{scale['id']}/approve"
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda _: c.post(url, json={}), range(2)))
        assert all(r.status_code == 200 for r in replies)
        ids = [o["client_order_id"] for o in c.get("/orders").json()["items"]]
        assert len(ids) == len(set(ids))
        assert c.get("/audit/verify").json()["valid"]


def test_gate_rate_limit_and_unsigned_or_changed_payload(tmp_path: Path) -> None:
    with client_at(tmp_path) as c:
        for i in range(30):
            raw, headers = signed(
                {"signal_id": f"rate_{i:04}", "symbol": "UNSUPPORTED", "side": "buy", "size": 0.001}
            )
            assert c.post("/gate/tradingview/A", content=raw, headers=headers).status_code == 200
        raw, headers = signed(
            {"signal_id": "rate_0030", "symbol": "UNSUPPORTED", "side": "buy", "size": 0.001}
        )
        assert c.post("/gate/tradingview/A", content=raw, headers=headers).status_code == 429
        assert c.post("/gate/tradingview/A", content=raw + b" ", headers=headers).status_code == 401
        assert c.get("/orders").json()["items"] == []


def test_restart_restores_reset_preset(tmp_path: Path) -> None:
    with client_at(tmp_path) as c:
        c.post("/replay/reset", json={"preset": "long_run"}).raise_for_status()
        c.post("/replay/seek", json={"tick_index": 500}).raise_for_status()
    with client_at(tmp_path) as c:
        assert c.get("/replay").json()["preset"] == "long_run"
        assert c.get("/portfolio").json()["tick_index"] == 500


def test_old_run_proposal_cannot_execute_after_reset(tmp_path: Path) -> None:
    with client_at(tmp_path) as c:
        for i in range(280):
            c.post("/replay/seek", json={"tick_index": i}).raise_for_status()
            items = c.get("/interventions").json()["items"]
            item = next(
                (p for p in items if p["status"] == "proposed" and p["kind"] == "pause_entries"),
                None,
            )
            if item:
                break
        assert item is not None
        c.post("/replay/reset", json={}).raise_for_status()
        response = c.post(f"/interventions/{item['id']}/approve", json={})
        assert response.status_code == 409
        assert response.json()["code"] == "inactive_run"
        assert c.get("/settings").json()["paused_entries"] == []


def test_failed_control_keeps_memory_and_database_consistent(tmp_path: Path, monkeypatch) -> None:
    import pytest

    with client_at(tmp_path) as c:
        desk = c.app.state.desk
        before = dict(desk.state)

        def fail(*args, **kwargs):
            raise ValueError("injected transaction failure")

        monkeypatch.setattr(desk, "emit", fail)
        with pytest.raises(ValueError, match="injected"):
            desk.control("seek", 3)
        assert desk.state == before
        assert desk.store.get("runs", "current") == before


def test_auto_permission_and_preauthorized_bound(tmp_path: Path) -> None:
    source = Catalog(k=60)
    source.replay.finish()
    for cap in (0, 100):
        settings = Settings(
            _env_file=None,
            GUARDIAN_DB_PATH=tmp_path / f"auto-{cap}.db",
            GUARDIAN_ALLOW_AUTO=True,
            GUARDIAN_OPTION_LOT_STEP="0.001",
        )
        with TestClient(create_app(settings, catalog=source)) as c:
            c.put(
                "/settings", json={"enforcement_mode": "auto", "preauth_max_reduction_pct": cap}
            ).raise_for_status()
            item = None
            for i in range(280):
                c.post("/replay/seek", json={"tick_index": i}).raise_for_status()
                item = next(
                    (p for p in c.get("/interventions").json()["items"] if p["kind"] == "scale"),
                    None,
                )
                if item:
                    break
            assert item is not None
            assert item["status"] == ("executed" if cap == 100 else "proposed")
            orders = c.get("/orders").json()["items"]
            assert bool(orders) == (cap == 100)
            assert all(o["reduce_only"] and o["strategy_id"] != "MANUAL" for o in orders)


def test_offline_replay_blocks_network_and_preserves_secrets(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    import ast
    import socket

    for file in Path("apps/api/guardian_api").glob("*.py"):
        tree = ast.parse(file.read_text())
        imports = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        imports += [
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        ]
        delta_imports = {name for name in imports if name.startswith("guardian_delta")}
        allowed = (
            {"guardian_delta.history", "guardian_delta.live"}
            if file.stem == "live_paper"
            else set()
        )
        assert delta_imports <= allowed

    def blocked(*args, **kwargs):
        raise AssertionError("Offline replay must not open a network connection")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    with client_at(tmp_path) as c:
        assert c.get("/live-paper/status").json()["enabled"] is False
        assert c.post("/live-paper/session").status_code == 409
        c.get("/portfolio").raise_for_status()
        c.post("/replay/seek", json={"tick_index": 4}).raise_for_status()
        c.post("/preview", json={"candidate_id": "e"}).raise_for_status()
        raw, headers = signed(
            {"signal_id": "private_signal_001", "symbol": "BTC-PERP", "side": "buy", "size": 0.001}
        )
        response = c.post("/gate/tradingview/A", content=raw, headers=headers)
        response.raise_for_status()
        assert response.json()["forwarded"] is False and response.json()["advisory"] is True
        audit = json.dumps(c.get("/audit").json()) + caplog.text
        assert "test-only-secret" not in audit
        assert headers["X-Guardian-Signature"] not in audit
        assert raw.decode() not in audit
        assert c.get("/orders").json()["items"] == []
    settings = Settings(
        _env_file=None, GUARDIAN_DB_PATH=tmp_path / "no-secret.db", GUARDIAN_GATE_SECRET=""
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as c:
        assert c.post("/gate/tradingview/A", content=raw, headers=headers).status_code == 503


def test_tick_event_waits_for_atomic_control(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    with client_at(tmp_path) as c, ThreadPoolExecutor(max_workers=1) as pool:
        desk = c.app.state.desk
        started = Event()
        finished = Event()
        desk.tick()

        def read_tick():
            started.set()
            result = desk.tick_event()
            finished.set()
            return result

        with desk.lock:
            future = pool.submit(read_tick)
            assert started.wait(timeout=1)
            assert not finished.wait(timeout=0.1)
        assert future.result(timeout=2)["tick_index"] == desk.state["tick_index"]
