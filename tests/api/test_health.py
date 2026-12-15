"""API skeleton tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from guardian_api.catalog import Catalog
from guardian_api.main import create_app
from guardian_api.settings import Settings


def make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        _env_file=None,
        GUARDIAN_MODE="testnet",
        ENFORCEMENT="suggest",
        GUARDIAN_DB_PATH=tmp_path / "guardian.db",
    )
    return TestClient(create_app(settings, catalog=Catalog(k=20)))


def test_healthz_and_health_alias(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        for path in ("/healthz", "/health"):
            response = client.get(path)
            assert response.status_code == 200
            body = response.json()
            assert body["status"] == "ok"
            assert body["service"] == "guardian-api"
            assert body["mode"] == "testnet"
            assert body["enforcement"] == "suggest"
            assert body["simulated"] is True
            assert isinstance(body["warm"], bool)


def test_health_is_in_openapi(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        schema = client.get("/openapi.json").json()
        assert "/healthz" in schema["paths"]
        assert "/health" in schema["paths"]


def test_database_file_is_created(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "guardian.db"
    settings = Settings(_env_file=None, GUARDIAN_DB_PATH=db_path)
    with TestClient(create_app(settings, catalog=Catalog(k=20))):
        pass
    assert db_path.exists()


def test_cached_startup_reports_context_readiness(tmp_path: Path, monkeypatch) -> None:
    import time

    import guardian_api.main as module

    source = Catalog(k=20)
    source.prepare(tmp_path / "replay-cache")
    loaded = Catalog(k=20)
    monkeypatch.setattr(module, "Catalog", lambda **kwargs: loaded)
    settings = Settings(_env_file=None, GUARDIAN_DB_PATH=tmp_path / "warm.db")
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json()["warm"] is False
        deadline = time.monotonic() + 10
        while not client.get("/health").json()["warm"] and time.monotonic() < deadline:
            time.sleep(0.05)
        assert client.get("/health").json()["warm"] is True
