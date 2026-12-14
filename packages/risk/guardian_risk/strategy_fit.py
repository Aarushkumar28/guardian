"""Historical portfolio fit using complete UTC days of observed strategy returns."""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from guardian_risk.tail import var_es

Sleeve = tuple[float, Mapping[int, float]]
DAY = 86400
HOUR = 3600
RECENT_DAYS = 30
MIN_TAIL_WINDOWS = 60


@dataclass(frozen=True)
class Fit:
    overlap_verdict: str
    days: int
    windows: int
    overlaps: dict[str, float]
    before_bets: float | None = None
    after_bets: float | None = None
    before_es: float | None = None
    after_es: float | None = None

    risk_note: str | None = None
    standalone_es: float | None = None
    diversification_benefit: float | None = None
    equal_risk_scale: float | None = None
    equal_risk_combined_es: float | None = None
    suggested_capital: float | None = None
    suggested_pct: float | None = None
    recent_before_es: float | None = None
    recent_after_es: float | None = None
    recent_windows: int = 0
    overlap_observations: int = 0
    recent_observations: int = 0
    recent_verdict: str | None = None

    @property
    def window_note(self) -> str | None:
        return (
            "Limited history: fewer than 60 two-day windows."
            if self.windows < MIN_TAIL_WINDOWS
            else None
        )

    @property
    def equal_risk_added_es(self) -> float | None:
        """Added ES with the candidate scaled to match the current book's ES."""
        if self.before_es is None or self.equal_risk_combined_es is None:
            return None
        return self.equal_risk_combined_es - self.before_es

    @property
    def incremental_es(self) -> float | None:
        """Additional historical tail loss equals proposed ES minus current ES."""
        if self.before_es is None or self.after_es is None:
            return None
        return self.after_es - self.before_es


def effective_bets(matrix: NDArray[np.float64]) -> float:
    """Participation ratio = trace(R)^2 / trace(R²) for a correlation matrix."""
    if (
        matrix.ndim != 2
        or matrix.shape[0] != matrix.shape[1]
        or not matrix.size
        or not np.allclose(matrix, matrix.T)
        or not np.allclose(matrix.diagonal(), 1)
        or not np.isfinite(matrix).all()
        or np.linalg.eigvalsh(matrix).min() < -1e-8
    ):
        raise ValueError("expected a positive semidefinite correlation matrix")
    return float(matrix.trace() ** 2 / np.square(matrix).sum())


def verdict(score: float) -> str:
    """Classify maximum signed Pearson overlap at 0.3 and 0.6 inclusive."""
    if score >= 0.6:
        return "Same bet"
    if score >= 0.3:
        return "Partly overlaps"
    return "Different"


def portfolio_fit(
    book: Mapping[str, Sleeve],
    candidate: Sleeve,
    *,
    as_of: int,
    portfolio_limit: float = 2500,
    budget_pct: float = 25,
) -> Fit:
    """Compare equal-window hourly correlation and allocation times compounded 48h returns.

    Inputs are end-labelled net hourly returns. Each historical two-day scenario
    starts with the requested capital per strategy. Adjacent windows overlap.
    """
    sleeves = [*book.values(), candidate]
    if any(not np.isfinite(capital) or capital <= 0 for capital, _ in sleeves):
        raise ValueError("positive finite allocations required")
    end = as_of // DAY * DAY
    if not np.isfinite(portfolio_limit) or portfolio_limit <= 0 or not 0 <= budget_pct <= 100:
        raise ValueError("invalid risk budget")
    daily = []
    dates = []
    for day in sorted({((t + DAY - 1) // DAY) * DAY for t in candidate[1] if t <= end}):
        times = range(day - DAY + HOUR, day + 1, HOUR)
        if all(all(t in series for t in times) for _, series in sleeves):
            daily.append([[series[t] for _, series in sleeves] for t in times])
            dates.append(day)
    count = len(dates)
    if count < RECENT_DAYS:
        missing = RECENT_DAYS - count
        unit = "day" if missing == 1 else "days"
        return Fit(
            f"Needs {missing} more {unit} of history", count, int((np.diff(dates) == DAY).sum()), {}
        )
    returns = np.asarray(daily)
    if not np.isfinite(returns).all() or np.any(returns < -1):
        raise ValueError("invalid hourly return")
    changes = (1 + returns).prod(axis=1)
    pnl = (changes[:-1] * changes[1:] - 1) * [capital for capital, _ in sleeves]
    consecutive = np.diff(dates) == DAY
    pnl = pnl[consecutive]
    if not len(pnl):
        return Fit("Needs consecutive days of history", count, 0, {})
    base_loss = -pnl[:, :-1].sum(axis=1)
    candidate_loss = -pnl[:, -1]
    before = var_es(base_loss).es
    after = var_es(-pnl.sum(axis=1)).es
    standalone = var_es(candidate_loss).es
    scale = before / standalone if before > 0 and standalone > 0 else None
    budget = before + portfolio_limit * budget_pct / 100
    capital = candidate[0]
    # The convex ES sublevel set contains zero, so feasible cent amounts form a prefix.
    low, high = 0, max(1, int(np.ceil(capital * 100)))
    if standalone > 0:
        while var_es(base_loss + candidate_loss * (high / 100 / capital)).es <= budget:
            high *= 2
    else:
        # A convex incremental ES with nonpositive asymptotic slope has no finite ceiling.
        high = 0
    while low < high:
        mid = (low + high + 1) // 2
        if var_es(base_loss + candidate_loss * (mid / 100 / capital)).es <= budget:
            low = mid
        else:
            high = mid - 1
    recent_days = np.asarray(dates) > end - RECENT_DAYS * DAY
    recent = np.asarray(dates)[1:][consecutive] > end - (RECENT_DAYS - 1) * DAY
    hourly = returns.reshape(-1, len(sleeves))
    overlaps: dict[str, float] = {}
    label = "Insufficient return variation"
    before_bets = after_bets = None
    recent_verdict = None
    if not book:
        label = "First algorithm, nothing to compare with yet"
        before_bets, after_bets = 0.0, 1.0
    elif np.all(np.ptp(hourly, axis=0) > 0):
        corr = np.corrcoef(hourly.T)
        overlaps = {key: float(corr[-1, i]) for i, key in enumerate(book)}
        label = verdict(max(overlaps.values()))
        before_bets = effective_bets(corr[:-1, :-1])
        after_bets = effective_bets(corr)
        recent_hourly = returns[recent_days].reshape(-1, len(sleeves))
        if recent_days.sum() == RECENT_DAYS and np.all(np.ptp(recent_hourly, axis=0) > 0):
            recent_verdict = verdict(float(np.corrcoef(recent_hourly.T)[-1, :-1].max()))
    note = (
        "Larger standalone risk: consider a smaller size"
        if book and standalone > before
        else "Standalone risk within baseline"
        if book
        else "First allocation"
    )
    return Fit(
        overlap_verdict=label,
        days=count,
        windows=len(pnl),
        overlaps=overlaps,
        before_bets=before_bets,
        after_bets=after_bets,
        before_es=before,
        after_es=after,
        risk_note=note,
        standalone_es=standalone,
        diversification_benefit=1 - after / (before + standalone)
        if before and standalone
        else None,
        equal_risk_scale=scale,
        equal_risk_combined_es=var_es(base_loss + candidate_loss * scale).es
        if scale is not None
        else None,
        suggested_capital=low / 100 if standalone else None,
        suggested_pct=low / capital if standalone else None,
        recent_before_es=var_es(base_loss[recent]).es if recent.any() else None,
        recent_after_es=var_es((base_loss + candidate_loss)[recent]).es if recent.any() else None,
        recent_windows=int(recent.sum()),
        overlap_observations=len(hourly),
        recent_observations=int(recent_days.sum()) * (DAY // HOUR),
        recent_verdict=recent_verdict,
    )


@dataclass(frozen=True)
class StrategyShock:
    day_end: int
    current_pnl: float
    candidate_pnl: float


def strategy_shock_results(
    book: Mapping[str, Sleeve], candidate: Sleeve, shock_days: list[int]
) -> list[StrategyShock]:
    """Historical shock P&L equals allocated capital times compounded intraday return."""
    sleeves = [*book.values(), candidate]
    result = []
    for day in sorted(set(shock_days)):
        hours = range(day - DAY + HOUR, day + 1, HOUR)
        if not all(all(t in series for t in hours) for _, series in sleeves):
            continue
        changes = [
            capital * (float(np.prod([1 + series[t] for t in hours])) - 1)
            for capital, series in sleeves
        ]
        result.append(StrategyShock(day, sum(changes[:-1]), changes[-1]))
    return result


@dataclass(frozen=True)
class PaperSize:
    suggested: float | None
    maximum: float | None
    reason: str


def paper_size(fit: Fit, default: float, cash: float) -> PaperSize:
    """Cap equal-risk size by the ES ceiling, half the cash, and twice the default."""
    if fit.suggested_capital is None or not fit.standalone_es:
        return PaperSize(None, None, "Not enough activity to size")
    maximum = np.floor(min(cash, fit.suggested_capital) * 100) / 100
    if not fit.before_es:
        size = min(maximum, cash / 2, default)
        reason = "Starter size based on your loss limit"
    else:
        size = min(maximum, cash / 2, default * 2, default * fit.before_es / fit.standalone_es)
        reason = "Based on matching your current book's standalone loss"
    size = np.floor(size * 100) / 100
    return PaperSize(float(size) if size >= 1 else None, float(maximum), reason)
