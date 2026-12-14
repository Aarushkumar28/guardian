from pathlib import Path

from fastapi.testclient import TestClient

from guardian_api.catalog import Catalog
from guardian_api.main import create_app
from guardian_api.settings import Settings
from guardian_api.web_runtime import hosted_app


def test_single_origin_runtime_serves_the_browser_and_keeps_api_lifespan(tmp_path: Path) -> None:
    assets = tmp_path / "web"
    assets.mkdir()
    (assets / "index.html").write_text("Guardian hosted demo")
    settings = Settings(_env_file=None, GUARDIAN_DB_PATH=tmp_path / "desk.db")
    with TestClient(hosted_app(create_app(settings, catalog=Catalog(k=20)), assets)) as client:
        assert client.get("/").text == "Guardian hosted demo"
        assert client.get("/api/healthz").json()["replay_loaded"]
        assert client.get("/api/paper-portfolio/risk").json()["report"] is None
        with client.websocket_connect("/api/stream") as stream:
            assert stream.receive_json()["simulated"]
