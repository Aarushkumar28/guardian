"""Versioned, declarative Marketplace strategies for batch and session execution."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict
from statistics import fmean, pstdev
from typing import Any, Self

from pydantic import Field, ValidationError, model_validator

from guardian_api.backtest import (
    AlphaTrend,
    BacktestConfig,
    ExecutionConfig,
    Side,
    StrategyRule,
    StrategySpec,
)
from guardian_api.desk import DeskError


class MomentumConfig(ExecutionConfig):
    lookback: int = Field(default=12, ge=2, le=500)
    entry_threshold: float = Field(default=0.01, gt=0, le=1)
    exit_threshold: float = Field(default=0, ge=-1, le=1)

    @model_validator(mode="after")
    def bands(self) -> Self:
        if self.exit_threshold >= self.entry_threshold:
            raise ValueError("momentum exit threshold must be below entry")
        return self


class BollingerConfig(ExecutionConfig):
    lookback: int = Field(default=20, ge=2, le=500)
    deviations: float = Field(default=2, gt=0, le=10)


class WindowRule:
    def __init__(self, limit: int, spec: StrategySpec) -> None:
        self.spec = spec
        self.limit = limit
        self.closes: list[float] = []
        self.previous: list[float] = []

    def add(self, close: float) -> bool:
        self.closes.append(close)
        if len(self.closes) > self.limit:
            self.closes.pop(0)
        return len(self.closes) == self.limit

    def checkpoint(self) -> dict[str, Any]:
        return {"closes": self.closes, "previous": self.previous}

    def restore(self, state: dict[str, Any]) -> None:
        self.closes = state["closes"]
        self.previous = state["previous"]


def momentum_return(close: float, earlier: float) -> float:
    """Percentage momentum is current close / historical close - 1."""
    return close / earlier - 1


def bollinger_stats(closes: list[float]) -> tuple[float, float]:
    """The center is the arithmetic mean and width uses population deviation."""
    return fmean(closes), pstdev(closes)


class Momentum(WindowRule):
    def __init__(self, config: MomentumConfig, symbol: str = "BTCUSD") -> None:
        super().__init__(
            config.lookback + 1,
            StrategySpec(
                f"{symbol[:3].lower()}-momentum",
                "1.0.0",
                f"{symbol[:3]} Momentum",
                "marketplace",
                symbol,
                "5m",
                "Price momentum is close divided by the close one lookback ago, minus one.",
                "Enter long on a cross above the positive entry threshold.",
                "Exit on a cross below the exit threshold.",
                "Target a fraction of decision equity, constrained by available cash and costs.",
                config.lookback + 1,
            ),
        )
        self.entry = config.entry_threshold
        self.exit = config.exit_threshold

    def evaluate(self, close: float, invested: bool) -> Side | None:
        if not self.add(close):
            return None
        current = momentum_return(close, self.closes[0])
        previous, self.previous = self.previous, [current]
        if not previous:
            return None
        if not invested and previous[0] <= self.entry < current:
            return "buy"
        if invested and previous[0] >= self.exit > current:
            return "sell"
        return None


class Bollinger(WindowRule):
    def __init__(self, config: BollingerConfig, symbol: str = "BTCUSD") -> None:
        super().__init__(
            config.lookback,
            StrategySpec(
                f"{symbol[:3].lower()}-mean-reversion",
                "1.0.0",
                f"{symbol[:3]} Mean Reversion",
                "marketplace",
                symbol,
                "5m",
                "Rolling mean and population standard deviation of finalized closes.",
                "Enter long when close crosses below the lower Bollinger Band.",
                "Exit when close crosses above the rolling mean.",
                "Target a fraction of decision equity, constrained by available cash and costs.",
                config.lookback,
            ),
        )
        self.deviations = config.deviations

    def evaluate(self, close: float, invested: bool) -> Side | None:
        if not self.add(close):
            return None
        mean, sigma = bollinger_stats(self.closes)
        if sigma == 0:
            self.previous = []
            return None
        lower, middle = close - (mean - self.deviations * sigma), close - mean
        previous, self.previous = self.previous, [lower, middle]
        if not previous:
            return None
        if not invested and previous[0] >= 0 > lower:
            return "buy"
        if invested and previous[1] <= 0 < middle:
            return "sell"
        return None


class BreakoutConfig(ExecutionConfig):
    lookback: int = Field(default=24, ge=2, le=500)


class Breakout(WindowRule):
    def __init__(self, config: BreakoutConfig) -> None:
        super().__init__(
            config.lookback + 1,
            StrategySpec(
                "btc-breakout",
                "1.0.0",
                "BTC Channel Breakout",
                "marketplace",
                "BTCUSD",
                "5m",
                "Compare each close with the preceding range.",
                "Enter above the preceding high.",
                "Exit below the preceding low.",
                "Target a fraction of decision equity.",
                config.lookback + 1,
            ),
        )

    def evaluate(self, close: float, invested: bool) -> Side | None:
        if not self.add(close):
            return None
        history = self.closes[:-1]
        if not invested and close > max(history):
            return "buy"
        if invested and close < min(history):
            return "sell"
        return None


def strategy_ids() -> tuple[str, ...]:
    return (
        "alpha-trend-btc",
        "alpha-trend-eth",
        "btc-momentum",
        "btc-mean-reversion",
        "eth-momentum",
        "eth-mean-reversion",
        "btc-breakout",
    )


def resolve(
    strategy_id: str,
    values: dict[str, Any] | None = None,
) -> tuple[StrategyRule, ExecutionConfig, str]:
    try:
        if strategy_id in ("alpha-trend-btc", "alpha-trend-eth"):
            ema = BacktestConfig.model_validate(values or {})
            instrument = "BTCUSD" if strategy_id.endswith("btc") else "ETHUSD"
            return AlphaTrend(ema, instrument), ema, "Trend following"
        if strategy_id in ("btc-momentum", "eth-momentum"):
            momentum = MomentumConfig.model_validate(values or {})
            return Momentum(momentum, strategy_id[:3].upper() + "USD"), momentum, "Momentum"
        if strategy_id in ("btc-mean-reversion", "eth-mean-reversion"):
            bands = BollingerConfig.model_validate(values or {})
            return Bollinger(bands, strategy_id[:3].upper() + "USD"), bands, "Mean reversion"
        if strategy_id == "btc-breakout":
            breakout = BreakoutConfig.model_validate(values or {})
            return Breakout(breakout), breakout, "Breakout"
    except ValidationError as exc:
        raise DeskError(422, "invalid_strategy_config") from exc
    raise DeskError(404, "marketplace_strategy_not_found")


def definitions() -> Iterator[dict[str, Any]]:
    for strategy_id in strategy_ids():
        rule, config, category = resolve(strategy_id)
        yield {
            **asdict(rule.spec),
            "source_type": "MARKETPLACE",
            "category": category,
            "description": rule.spec.indicator,
            "instrument_ids": [rule.spec.instrument],
            "supported_intervals": [rule.spec.resolution],
            "supported_market_modes": ["historical_backtest", "historical_paper_replay"],
            "execution_assumptions": {"funding": "excluded", "fill": "next_contiguous_candle_open"},
            "parameter_schema": type(config).model_json_schema(),
            "default_parameters": config.model_dump(),
            "fictional": True,
            "creator": demo_creator(strategy_id),
        }


def demo_creator(strategy_id: str) -> str:
    return {
        "eth-momentum": "Harbor Signals",
        "eth-mean-reversion": "Meridian Systems",
        "btc-breakout": "Range Research",
    }.get(strategy_id, "Guardian Research")
