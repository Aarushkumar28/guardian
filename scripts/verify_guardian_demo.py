"""Verify the recorded paper flow against a disposable account and the local candle store."""

from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from guardian_api.catalog import Catalog
from guardian_api.main import create_app
from guardian_api.settings import Settings


def main() -> None:
    with TemporaryDirectory() as folder:
        config = Settings(db_path=Path(folder) / "desk.db", market_db_path=Path("data/market.db"))
        with TestClient(create_app(config, catalog=Catalog(k=120))) as client:
            start = client.post("/paper-demo/open")
            start.raise_for_status()
            fits = {
                key: client.get(f"/paper-portfolio/subscription-fit/{key}").json()
                for key in ("alpha-trend-eth", "btc-mean-reversion")
            }
            eth = fits["alpha-trend-eth"]
            mean = fits["btc-mean-reversion"]
            assert eth["subscribe_capital"] > mean["subscribe_capital"]
            assert mean["end"] <= start.json()["cursor"]
            print(
                "Candidate fit",
                eth["overlap_verdict"],
                eth["subscribe_capital"],
                mean["overlap_verdict"],
                mean["subscribe_capital"],
            )
            added = client.post(
                "/historical-paper/subscriptions",
                json={
                    "strategy_id": "alpha-trend-eth",
                    "allocated_capital": eth["subscribe_capital"],
                    "request_id": "release-proof-eth",
                },
            )
            added.raise_for_status()
            client.post(
                f"/historical-paper/subscriptions/{added.json()['id']}/control",
                json={"action": "start"},
            ).raise_for_status()
            before = client.get("/paper-portfolio/risk").json()
            mark = client.post("/paper-demo/step")
            mark.raise_for_status()
            suggestion = mark.json()["suggestion"]
            assert suggestion, "The first recorded shock did not produce an open-position reduction"
            shock = client.get("/paper-portfolio/risk").json()
            assert suggestion["before"] == shock["report"]["es95"]
            outcome = {"snapshot_id": suggestion["snapshot_id"], "action": "approve"}
            client.post("/kill", json={"reason": "Verify the paper kill switch"})
            assert client.post("/paper-demo/decision", json=outcome).json()["code"] == "kill_switch"
            client.post("/unkill", json={"note": "Resume the recorded paper check"})
            decision = client.post("/paper-demo/decision", json=outcome)
            decision.raise_for_status()
            result = decision.json()
            assert result["status"] == "executed"
            assert all(row["side"] == "sell" for row in result["fills"])
            total = sum(row["contracts"] for row in result["fills"])
            assert total == sum(suggestion["cuts"].values())
            assert client.post("/paper-demo/decision", json=outcome).json() == result
            assert client.get("/audit/verify").json()["valid"]
            print(
                "Paper reduction verified",
                before["market_as_of"],
                shock["market_as_of"],
                suggestion["before"],
                suggestion["after"],
                total,
            )


if __name__ == "__main__":
    main()
