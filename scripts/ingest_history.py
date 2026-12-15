"""Reproduce a finalized Delta India dataset with unauthenticated GETs."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from guardian_api.market_data import HistoryWindow, MarketStore, candle_time, ingest
from guardian_api.settings import get_settings
from guardian_delta.history import DELTA_INDIA, DeltaHistory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--symbols", nargs="+", choices=["BTCUSD", "ETHUSD"], default=["BTCUSD", "ETHUSD"]
    )
    parser.add_argument("--start", required=True, help="Inclusive ISO 8601 with timezone")
    parser.add_argument("--end", required=True, help="Exclusive ISO 8601 with timezone")
    parser.add_argument("--resolution", default="5m")
    parser.add_argument("--database", type=Path)
    parser.add_argument("--incremental", action="store_true", help="Fetch only missing UTC ranges")
    args = parser.parse_args()
    store = MarketStore(args.database or get_settings().market_db_path)
    try:
        start, end = candle_time(args.start), candle_time(args.end)
        now = datetime.now(UTC)
        complete = True
        with httpx.Client(base_url=DELTA_INDIA, timeout=20) as http:
            delta = DeltaHistory(http)
            for symbol in dict.fromkeys(args.symbols):
                window = HistoryWindow(symbol, args.resolution, start, end)
                report = ingest(delta, store, window, now=now, incremental=args.incremental)
                complete &= not (
                    report.validation_failures or report.missing or report.incomplete_excluded
                )
                print(
                    json.dumps(
                        {
                            **report.dataset(),
                            "inserted": report.inserted,
                            "requests": report.requests,
                        }
                    ),
                    flush=True,
                )
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    if not complete:
        parser.exit(
            2, "At least one requested dataset has incomplete coverage or invalid observations.\n"
        )


if __name__ == "__main__":
    main()
