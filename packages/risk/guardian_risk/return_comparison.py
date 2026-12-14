"""Pure observed-return alignment and correlation, separate from frozen scenario risk."""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise
from statistics import StatisticsError, correlation
from typing import Literal

from scipy.stats import rankdata

Method = Literal["pearson", "spearman"]
Aligned = tuple[int, float, float]


@dataclass(frozen=True, slots=True)
class ReturnBar:
    """A reported close and the net return for its preceding base interval."""

    ts: int
    value: float | None
    equity: float
    notional: float | None = None


@dataclass(frozen=True, slots=True)
class Coefficient:
    value: float | None
    count: int
    reason: str | None


def aggregate(bars: list[ReturnBar], frequency: int, *, base: int = 300) -> dict[int, float]:
    """Complete UTC end-labelled buckets compound as product(1+r)-1."""

    if base <= 0 or frequency <= 0 or frequency % base:
        raise ValueError("incompatible frequency")
    ordered = sorted(bars, key=lambda row: row.ts)
    if any(a.ts == b.ts for a, b in pairwise(ordered)):
        raise ValueError("duplicate return timestamp")
    groups: dict[int, list[float]] = {}
    for idx, row in enumerate(ordered):
        if row.ts < 0 or row.ts % base:
            raise ValueError("unaligned return timestamp")
        previous = ordered[idx - 1] if idx else None
        if (
            previous is None
            or previous.ts != row.ts - base
            or not math.isfinite(previous.equity)
            or previous.equity <= 0
            or not math.isfinite(row.equity)
            or row.equity < 0
            or row.value is None
            or not math.isfinite(row.value)
            or row.value < -1
        ):
            continue
        stop = ((row.ts + frequency - 1) // frequency) * frequency
        groups.setdefault(stop, []).append(row.value)
    return {
        stop: math.prod(1 + r for r in values) - 1
        for stop, values in groups.items()
        if len(values) == frequency // base
    }


def align(left: dict[int, float], right: dict[int, float]) -> list[Aligned]:
    """Join two like-frequency series strictly on the UTC interval end."""

    return [(ts, left[ts], right[ts]) for ts in sorted(left.keys() & right.keys())]


def coefficient(
    left: list[float], right: list[float], method: Method, *, minimum: int = 30
) -> Coefficient:
    """Pearson is centered covariance / product of deviations, Spearman ranks ties by average."""

    size = len(left)
    if len(right) != size or not all(map(math.isfinite, (*left, *right))):
        return Coefficient(None, min(size, len(right)), "invalid")
    if size < max(2, minimum):
        return Coefficient(None, size, "insufficient")
    if method == "spearman":
        left, right = list(rankdata(left)), list(rankdata(right))
    try:
        value = correlation(left, right)
    except StatisticsError:
        return Coefficient(None, size, "constant")
    return Coefficient(max(-1.0, min(1.0, value)), size, None)


def rolling(
    rows: list[Aligned], method: Method, window: int, frequency: int
) -> list[tuple[int, float | None]]:
    """Trailing complete windows, with no use of observations after the labeled timestamp."""

    if window < 2 or frequency <= 0:
        raise ValueError("invalid rolling window")
    result: list[tuple[int, float | None]] = []
    for i in range(window - 1, len(rows)):
        stop = rows[i][0]
        first = i + 1 - window
        if stop - rows[first][0] != (window - 1) * frequency:
            result.append((stop, None))
            continue
        section = rows[first : i + 1]
        value = coefficient(
            [r[1] for r in section], [r[2] for r in section], method, minimum=window
        )
        result.append((stop, value.value))
    return result
