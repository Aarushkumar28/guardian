"""Dated comparison of trend-following with a modelled BTC options seller."""

from dataclasses import asdict
from math import log
from typing import Any

from guardian_api.market_data import MarketStore, interval
from guardian_api.marketplace import backtestable, verified_dataset
from guardian_risk.historical_shock import (
    REFERENCE_CAPITAL,
    SHOCK_THRESHOLD,
    VOL_LOOKBACK,
    shock_day,
)

DAY = 86400


def dated_shocks(store: MarketStore) -> dict[str, Any]:
    dataset = next((r for r in store.datasets("BTCUSD", "5m") if backtestable(r)), None)
    if dataset is None:
        return {"simulated": True, "rows": [], "dataset_id": None}
    _, bars = verified_dataset(store, dataset)
    step = interval("5m")
    per_day = DAY // step
    hours = [i for i, bar in enumerate(bars) if bar.ts % DAY == 0]
    returns: list[float] = []
    rows = []
    previous_close = None
    for i in hours:
        if i + per_day > len(bars):
            break
        bar, last = bars[i], bars[i + per_day - 1]
        row = shock_day(bar.ts, bar.open, last.close, returns)
        if row is not None:
            rows.append(asdict(row))
        if previous_close is not None:
            returns.append(log(last.close / previous_close))
        previous_close = last.close
    return {
        "simulated": True,
        "rows": rows,
        "dataset_id": dataset["id"],
        "start": bars[0].ts,
        "end": bars[-1].ts + step,
        "capital": REFERENCE_CAPITAL,
        "shock_threshold": SHOCK_THRESHOLD,
        "vol_lookback": VOL_LOOKBACK,
        "trend_better_days": sum(row["trend_pnl"] > row["options_pnl"] for row in rows),
        "trend_worst_pnl": min((row["trend_pnl"] for row in rows), default=None),
        "options_worst_pnl": min((row["options_pnl"] for row in rows), default=None),
    }
