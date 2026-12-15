"""Immediate fixed-position sensitivity for linear contracts."""

from collections import defaultdict
from collections.abc import Iterable


def fixed_shock(
    positions: Iterable[tuple[str, str, float]], symbol: str, move: float
) -> dict[str, float]:
    """Strategy P&L = sum(signed USD notional * fractional spot move)."""
    changes: dict[str, float] = defaultdict(float)
    for strategy, instrument, notional in positions:
        if instrument == symbol:
            changes[strategy] += notional * move
    return dict(changes)


def hourly_book_volatility(
    equity: list[dict[int, float]], cash: float, hour: int
) -> tuple[float | None, int]:
    """Sample standard deviation of contiguous hourly sum(equity)/previous sum minus one."""
    from itertools import pairwise
    from statistics import stdev

    if not equity:
        return None, 0
    common = sorted(set.intersection(*(set(series) for series in equity)))
    totals = [cash + sum(series[ts] for series in equity) for ts in common]
    returns = [
        totals[i + 1] / totals[i] - 1
        for i, (start, end) in enumerate(pairwise(common))
        if end - start == hour and totals[i] > 0
    ]
    return (stdev(returns) if len(returns) >= 30 else None), len(returns)
