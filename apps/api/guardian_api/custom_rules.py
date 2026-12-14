"""Bounded declarative indicators and rules for the shared long-only executor."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from statistics import fmean
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from guardian_api.backtest import EMA, ExecutionConfig, Side, StrategySpec
from guardian_api.strategy_registry import bollinger_stats, momentum_return

IndicatorId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,23}$")]
Kind = Literal["close", "ema", "sma", "rsi", "momentum", "bollinger"]
Operator = Literal["crosses_above", "crosses_below", "above", "below"]


class StrictConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


class Indicator(StrictConfig):
    id: IndicatorId
    kind: Kind
    period: int | None = Field(default=None, ge=1, le=500)
    band: Literal["lower", "middle", "upper"] | None = None
    deviations: float | None = Field(default=None, gt=0, le=10)

    @model_validator(mode="after")
    def check_kind(self) -> Self:
        if (self.kind == "close") != (self.period is None):
            raise ValueError("only closing price omits an indicator period")
        if self.kind in ("rsi", "bollinger") and (self.period or 0) < 2:
            raise ValueError("RSI and Bollinger require at least two periods")
        if (self.band is not None or self.deviations is not None) and self.kind != "bollinger":
            raise ValueError("band parameters require Bollinger")
        return self

    @property
    def warmup(self) -> int:
        return (self.period or 1) + int(self.kind in ("rsi", "momentum"))


class Condition(StrictConfig):
    operator: Operator
    left: IndicatorId
    right: IndicatorId | float


class CustomConfig(StrictConfig):
    schema_version: Literal[1] = 1
    name: Annotated[str, Field(min_length=1, max_length=80)]
    description: str = Field(default="", max_length=400)
    instrument: Literal["BTCUSD", "ETHUSD"]
    timeframe: Literal["5m"] = "5m"
    indicators: tuple[Indicator, ...] = Field(min_length=1, max_length=8, strict=False)
    entry: Condition
    exit: Condition
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)

    @model_validator(mode="after")
    def check_rules(self) -> Self:
        indicators = {i.id: i for i in self.indicators}
        if not self.name.strip() or len(indicators) != len(self.indicators):
            raise ValueError("name is required and indicator IDs must be unique")
        if (
            "fast" in indicators
            and "slow" in indicators
            and indicators["fast"].kind == indicators["slow"].kind == "ema"
            and (indicators["fast"].period or 0) >= (indicators["slow"].period or 0)
        ):
            raise ValueError("fast EMA must be shorter than slow EMA")
        for rule in (self.entry, self.exit):
            if rule.left not in indicators or (
                isinstance(rule.right, str) and rule.right not in indicators
            ):
                raise ValueError("unknown indicator reference")
            if isinstance(rule.right, float):
                kind = indicators[rule.left].kind
                if (kind == "rsi" and not 0 <= rule.right <= 100) or (
                    kind == "momentum" and rule.right < -1
                ):
                    raise ValueError("threshold outside indicator range")
        return self


@dataclass
class WilderRSI:
    period: int
    previous: float | None = None
    count: int = 0
    gain: float = 0.0
    loss: float = 0.0

    def update(self, close: float) -> float | None:
        """Wilder RSI uses the first N-change means, then alpha=1/N for gains and losses."""
        previous, self.previous = self.previous, close
        if previous is None:
            return None
        up, down = max(close - previous, 0), max(previous - close, 0)
        if self.count < self.period:
            self.gain += up / self.period
            self.loss += down / self.period
            self.count += 1
            if self.count < self.period:
                return None
        else:
            self.gain += (up - self.gain) / self.period
            self.loss += (down - self.loss) / self.period
        if self.loss == 0:
            return 100.0 if self.gain else 50.0
        return 100 - 100 / (1 + self.gain / self.loss)


@dataclass
class IndicatorState:
    spec: Indicator
    ema: EMA | None = None
    rsi: WilderRSI | None = None
    window: list[float] = field(default_factory=list)

    def step(self, close: float) -> float | None:
        spec = self.spec
        if spec.kind == "close":
            return close
        period = spec.period
        assert period is not None
        if spec.kind == "ema":
            if self.ema is None:
                self.ema = EMA(period)
            return self.ema.update(close)
        if spec.kind == "rsi":
            if self.rsi is None:
                self.rsi = WilderRSI(period)
            return self.rsi.update(close)
        size = period + int(spec.kind == "momentum")
        self.window.append(close)
        if len(self.window) > size:
            self.window.pop(0)
        if len(self.window) < size:
            return None
        if spec.kind == "momentum":
            return momentum_return(close, self.window[0])
        if spec.kind == "sma":
            return fmean(self.window)
        mean, deviation = bollinger_stats(self.window)
        if deviation == 0:
            return None
        direction = {"lower": -1, "middle": 0, "upper": 1}[spec.band or "lower"]
        return mean + direction * (spec.deviations or 2) * deviation


def expression(rule: Condition) -> str:
    return f"{rule.left} {rule.operator.replace('_', ' ')} {rule.right}"


class CustomRule:
    def __init__(self, strategy_id: str, version: str, config: CustomConfig) -> None:
        self.config = config
        self.spec = StrategySpec(
            strategy_id,
            version,
            config.name.strip(),
            "custom",
            config.instrument,
            config.timeframe,
            config.description or "Declarative strategy with independently configured rules",
            expression(config.entry),
            expression(config.exit),
            "Long-only; target a fraction of decision equity within paper capital.",
            max(i.warmup for i in config.indicators),
        )
        self.indicators = {i.id: IndicatorState(i) for i in config.indicators}
        self.previous: dict[str, float | None] = {}
        self.seen = 0

    @staticmethod
    def eligible(
        condition: Condition,
        values: dict[str, float | None],
        previous: dict[str, float | None],
    ) -> bool:
        def spread(row: dict[str, float | None]) -> float | None:
            left = row.get(condition.left)
            right = (
                row.get(condition.right) if isinstance(condition.right, str) else condition.right
            )
            return None if left is None or right is None else left - right

        current = spread(values)
        if current is None:
            return False
        match condition.operator:
            case "above":
                return current > 0
            case "below":
                return current < 0
            case "crosses_above":
                prior = spread(previous)
                return prior is not None and prior <= 0 < current
            case "crosses_below":
                prior = spread(previous)
                return prior is not None and prior >= 0 > current

    def evaluate(self, close: float, invested: bool) -> Side | None:
        values = {name: state.step(close) for name, state in self.indicators.items()}
        previous, self.previous = self.previous, values
        self.seen += 1
        if self.seen < self.spec.warmup_bars:
            return None
        rule = self.config.exit if invested else self.config.entry
        if not self.eligible(rule, values, previous):
            return None
        return "sell" if invested else "buy"

    def checkpoint(self) -> dict[str, Any]:
        return {
            "previous": self.previous,
            "seen": self.seen,
            "indicators": {
                name: {
                    "ema": asdict(state.ema) if state.ema else None,
                    "rsi": asdict(state.rsi) if state.rsi else None,
                    "window": state.window,
                }
                for name, state in self.indicators.items()
            },
        }

    def restore(self, data: dict[str, Any]) -> None:
        self.previous = data["previous"]
        self.seen = data["seen"]
        for name, saved in data["indicators"].items():
            state = self.indicators[name]
            state.window = saved["window"]
            state.ema = EMA(**saved["ema"]) if saved["ema"] else None
            state.rsi = WilderRSI(**saved["rsi"]) if saved["rsi"] else None


def templates() -> dict[str, Any]:
    def form(
        name: str,
        indicators: list[dict[str, Any]],
        entry: Condition,
        exit_: Condition,
    ) -> dict[str, Any]:
        config = CustomConfig(
            name=name,
            instrument="BTCUSD",
            indicators=tuple(Indicator(**i) for i in indicators),
            entry=entry,
            exit=exit_,
        )
        return config.model_dump(mode="json")

    def above(a: str, b: str | float) -> Condition:
        return Condition(left=a, right=b, operator="crosses_above")

    def below(a: str, b: str | float) -> Condition:
        return Condition(left=a, right=b, operator="crosses_below")

    return {
        "ema": form(
            "My EMA Bot",
            [
                {"id": "fast", "kind": "ema", "period": 20},
                {"id": "slow", "kind": "ema", "period": 50},
            ],
            above("fast", "slow"),
            below("fast", "slow"),
        ),
        "rsi": form(
            "My RSI Bot",
            [{"id": "rsi", "kind": "rsi", "period": 14}],
            below("rsi", 30),
            above("rsi", 60),
        ),
        "momentum": form(
            "My Momentum Bot",
            [{"id": "momentum", "kind": "momentum", "period": 24}],
            above("momentum", 0.01),
            below("momentum", 0),
        ),
        "bollinger": form(
            "My Bollinger Bot",
            [
                {"id": "price", "kind": "close"},
                {"id": "lower", "kind": "bollinger", "period": 20, "band": "lower"},
                {"id": "middle", "kind": "bollinger", "period": 20, "band": "middle"},
            ],
            below("price", "lower"),
            above("price", "middle"),
        ),
    }
