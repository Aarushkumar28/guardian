"""Compute the Marketplace comparison period from previously ingested Delta India candles."""

import argparse
from datetime import UTC, datetime
from pathlib import Path

from guardian_api.market_data import MarketStore
from guardian_api.marketplace import BacktestRequest, backtestable, start_backtest
from guardian_api.settings import get_settings
from guardian_api.strategy_registry import definitions

WINDOW_SECONDS = 90 * 86400


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--days", type=int, default=WINDOW_SECONDS // 86400)
    args = parser.parse_args()
    store = MarketStore(args.database or get_settings().market_db_path)
    listings = list(definitions())
    markets = {(item["instrument"], item["resolution"]) for item in listings}
    datasets = {
        key: [report for report in store.datasets(*key) if backtestable(report)] for key in markets
    }
    if not all(datasets.values()):
        parser.exit(1, "Ingest complete Delta India datasets for BTCUSD and ETHUSD first.\n")
    end = min(max(row["finalized_end"] for row in reports) for reports in datasets.values())
    start = end - args.days * 86400
    selected = {}
    for key, reports in datasets.items():
        dataset = next(
            (r for r in reports if r["request"]["start"] <= start <= end <= r["finalized_end"]),
            None,
        )
        if dataset is None:
            parser.exit(1, f"No common contiguous {args.days}-day window for {key[0]}.\n")
        selected[key] = dataset["id"]

    print(f"{datetime.fromtimestamp(start, UTC)} to {datetime.fromtimestamp(end, UTC)}")
    for item in listings:
        request = BacktestRequest(
            dataset_id=selected[(item["instrument"], item["resolution"])], start=start, end=end
        )
        result = start_backtest(store, request, item["strategy_id"])
        metrics = result["metrics"]
        print(
            f"{item['name']}: {metrics['total_return']:+.2%} return, "
            f"{metrics['max_drawdown']:.2%} drawdown, {len(result['equity'])} candles · "
            f"{result['run_id']}"
        )


if __name__ == "__main__":
    main()
