"""Historical fit of recorded strategy sleeves at their subscribed capital."""

import gzip
import json
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from guardian_api.backtest import EXECUTION_MODE, EXECUTION_VERSION
from guardian_api.custom_store import saved_rule
from guardian_api.historical_paper import PaperDesk
from guardian_api.historical_shocks import dated_shocks
from guardian_api.intelligence import mark
from guardian_api.strategy_registry import resolve
from guardian_risk.return_comparison import aggregate
from guardian_risk.strategy_fit import (
    DAY,
    MIN_TAIL_WINDOWS,
    paper_size,
    portfolio_fit,
    strategy_shock_results,
)


def subscription_fit(
    paper: PaperDesk,
    strategy_id: str,
    limit: float,
    budget_pct: float,
    cash: float,
    through: int | None = None,
    version: str | None = None,
) -> dict[str, Any]:
    if version is not None:
        with paper.store.open() as db:
            rule, default = saved_rule(db, strategy_id, version, {})
    else:
        rule, default, _ = resolve(strategy_id)
    subscribed = [x for x in paper.subscriptions() if not x["released"]]
    requests = [
        (x["strategy_id"], x["strategy_version"], x["config"], x["allocated_capital"])
        for x in subscribed
    ]
    requests.append(
        (strategy_id, rule.spec.strategy_version, default.model_dump(), default.initial_capital)
    )
    runs: dict[int, Any] = {}
    if paper.market.path.is_file():
        with closing(paper.market.connect(read_only=True)) as db:
            for (packed,) in db.execute("SELECT body FROM backtests ORDER BY rowid DESC"):
                run = json.loads(gzip.decompress(packed))
                if (
                    run["execution_mode"] != EXECUTION_MODE
                    or run.get("execution_version", 1) != EXECUTION_VERSION
                    or run["return_frequency"] != "5m"
                ):
                    continue
                for i, (key, version, config, _) in enumerate(requests):
                    if (
                        key != run["strategy_id"]
                        or version != run["strategy_version"]
                        or any(
                            run["config"].get(k) != v
                            for k, v in config.items()
                            if k != "initial_capital"
                        )
                    ):
                        continue
                    span = run["end"] - run["start"]
                    if i not in runs or (run["end"], span) > (
                        runs[i]["end"],
                        runs[i]["end"] - runs[i]["start"],
                    ):
                        runs[i] = run
    if len(runs) != len(requests):
        return {"simulated": True, "available": False}
    end = min(run["end"] for run in runs.values())
    if through is not None:
        end = min(end, through)
    sleeves = [
        (capital, aggregate([mark(row) for row in runs[i]["equity"]], 3600))
        for i, (_, _, _, capital) in enumerate(requests)
    ]
    names = [x["name"] for x in subscribed]
    book = {
        name if names.count(name) == 1 else f"{name} ({i + 1})": sleeves[i]
        for i, name in enumerate(names)
    }
    fit = portfolio_fit(
        book,
        sleeves[-1],
        as_of=end,
        portfolio_limit=limit,
        budget_pct=budget_pct,
    )
    sizing = paper_size(fit, default.initial_capital, cash)
    shocks = []
    if fit.after_bets is None:
        dates = [
            int(datetime.fromisoformat(row["date"]).replace(tzinfo=UTC).timestamp()) + DAY
            for row in dated_shocks(paper.market)["rows"]
        ]
        shocks = strategy_shock_results(book, sleeves[-1], [day for day in dates if day <= end])
    return {
        "simulated": True,
        "available": True,
        "end": end,
        "budget_pct": budget_pct,
        "window_note": fit.window_note,
        "recent_window_note": "Recent estimate uses fewer than 60 two-day windows."
        if fit.recent_windows < MIN_TAIL_WINDOWS
        else None,
        "incremental_es": fit.incremental_es,
        "equal_risk_added_es": fit.equal_risk_added_es,
        "subscribe_capital": sizing.suggested,
        "max_capital": sizing.maximum,
        "sizing_note": sizing.reason,
        "strategy_count": len(book),
        "shock_days": [asdict(row) for row in shocks],
        **asdict(fit),
    }
