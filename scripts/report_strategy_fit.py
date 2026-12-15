"""Compare recorded Marketplace runs on the full shared history."""

import argparse
import gzip
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from typing import Any

from guardian_api.intelligence import mark
from guardian_risk.return_comparison import aggregate
from guardian_risk.strategy_fit import portfolio_fit


def read_run(db: sqlite3.Connection, key: str) -> dict[str, Any]:
    row = db.execute("SELECT body FROM backtests WHERE id=?", (key,)).fetchone()
    if row is None:
        raise ValueError(f"Unknown recorded run {key}")
    run: dict[str, Any] = json.loads(gzip.decompress(row[0]))
    return run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline")
    parser.add_argument("candidates", nargs="+")
    parser.add_argument("--database", type=Path, default=Path("data/market.db"))
    parser.add_argument("--capital", type=float, default=10000)
    parser.add_argument("--budget-pct", type=float, default=25)
    parser.add_argument("--portfolio-limit", type=float, default=2500)
    args = parser.parse_args()
    with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        runs = [read_run(db, key) for key in [args.baseline, *args.candidates]]
    end = min(run["end"] for run in runs)
    sleeves = [
        (args.capital, aggregate([mark(row) for row in run["equity"]], 3600)) for run in runs
    ]
    book = {runs[0]["strategy"]["name"]: sleeves[0]}
    for run, sleeve in zip(runs[1:], sleeves[1:], strict=True):
        name = run["strategy"]["name"]
        fit = portfolio_fit(
            book,
            sleeve,
            as_of=end,
            budget_pct=args.budget_pct,
            portfolio_limit=args.portfolio_limit,
        )
        print(
            json.dumps(
                dict(
                    candidate=name,
                    as_of=end,
                    window_note=fit.window_note,
                    incremental_es=fit.incremental_es,
                    equal_risk_added_es=fit.equal_risk_added_es,
                    **asdict(fit),
                )
            )
        )


if __name__ == "__main__":
    main()
