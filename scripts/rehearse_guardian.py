"""Prepare an isolated historical paper rehearsal and pause at the first shared BTC position."""

import argparse
import json
from pathlib import Path
from typing import Any

from guardian_api.custom_rules import templates
from guardian_api.custom_store import CustomStore
from guardian_api.experience import ExperienceDesk, Recording
from guardian_api.market_data import MarketStore
from guardian_api.paper_storage import STEP


def prepare(directory: Path, *, distinct: bool = False) -> dict[str, Any]:
    directory.mkdir(parents=True, exist_ok=False)
    tape = Recording()
    desk = ExperienceDesk(MarketStore(directory / "market.db"), directory / "paper.db", tape)
    desk.recover()
    start = desk.frame()
    session = start["session_id"]
    strategy = "btc-breakout" if distinct else "btc-momentum"
    desk.subscribe(strategy, 10000, {}, "demo-marketplace", session_id=session)
    bots = CustomStore(desk.store, desk.market)
    config = templates()["ema" if distinct else "momentum"]
    if not distinct:
        config["indicators"][0]["period"] = 12
        config["entry"]["operator"] = "above"
        config["exit"]["operator"] = "below"
    draft = bots.save(config)
    key = draft["strategy_id"]
    version = bots.publish(key)["definition"]["strategy_version"]
    desk.subscribe(key, 10000, {}, "demo-custom", session_id=session, version=version)
    initial = desk.frame()
    for _ in range((tape.end - start["as_of"]) // STEP):
        desk.tick(False)
        positions = desk.account()["positions"]
        if len(positions) == 2 and all(p["contracts"] >= 2 for p in positions):
            break
    else:
        raise RuntimeError("No eligible collision inside the recorded interval")
    desk.control_session("pause", session, None, 1, None)
    frame = desk.frame()
    return {
        "simulated": True,
        "start": start["as_of"],
        "as_of": frame["as_of"],
        "historical_replay": frame["observed"],
        "initial_instances": initial["instances"],
        "activity": frame["activity"],
        "positions": positions,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_directory", type=Path)
    parser.add_argument("--distinct", action="store_true", help="Use breakout and EMA crossover")
    args = parser.parse_args()
    print(json.dumps(prepare(args.new_directory, distinct=args.distinct), indent=2))
