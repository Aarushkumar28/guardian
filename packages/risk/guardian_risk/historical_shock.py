"""Model the options seller and backtest a causal trend position on a dated BTC shock."""

from dataclasses import dataclass
from datetime import UTC, datetime
from math import sqrt
from statistics import stdev

from guardian_risk.bs import bs_price

VOL_LOOKBACK = 30
SHOCK_THRESHOLD = 0.05
REFERENCE_CAPITAL = 10_000
STRIKE_WIDTH = 0.03
TENOR_DAYS = 10


@dataclass(frozen=True)
class ShockDay:
    date: str
    spot_return: float
    trend_pnl: float
    options_pnl: float


def shock_day(
    start: int, opening: float, close: float, prior_returns: list[float]
) -> ShockDay | None:
    """D earns sign(sum of prior three log returns) times spot return times capital.

    C shorts one OTM call and put, each on half the reference notional.
    Reprice at the close after one day of decay with fixed prior 30-day vol.
    """
    move = close / opening - 1
    if len(prior_returns) < VOL_LOOKBACK or abs(move) < SHOCK_THRESHOLD:
        return None
    volatility = stdev(prior_returns[-VOL_LOOKBACK:]) * sqrt(365)
    if volatility <= 0:
        return None
    trend = sum(prior_returns[-3:])
    direction = (trend > 0) - (trend < 0)
    options_pnl = 0.0
    for kind, width in (("call", STRIKE_WIDTH), ("put", -STRIKE_WIDTH)):
        strike = opening * (1 + width)
        entry = float(bs_price(opening, strike, TENOR_DAYS / 365, volatility, 0, kind=kind))
        exit_ = float(bs_price(close, strike, (TENOR_DAYS - 1) / 365, volatility, 0, kind=kind))
        options_pnl += (entry - exit_) * REFERENCE_CAPITAL / (2 * opening)
    return ShockDay(
        datetime.fromtimestamp(start, UTC).date().isoformat(),
        move,
        direction * REFERENCE_CAPITAL * move,
        options_pnl,
    )
