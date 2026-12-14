"""Deterministic strategy signals and linear-perpetual backtest accounting."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from itertools import pairwise
from math import sqrt
from statistics import fmean, stdev
from typing import Any, Literal, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from guardian_api.market_data import SOURCE, Candle, Contract, integrity, interval

Side = Literal["buy", "sell"]
EXECUTION_MODE = "historical_backtest"
EXECUTION_VERSION = 1
ANNUAL_DAYS = 365
MIN_VOL_RETURNS = 288  # 24 hours at five-minute sampling.


class ExecutionConfig(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, allow_inf_nan=False, validate_default=True
    )

    initial_capital: float = Field(default=10000, ge=1, le=10_000_000)
    allocation: float = Field(default=0.25, gt=0, le=1)
    fee_bps: float = Field(default=5, ge=0, le=100)
    slippage_bps: float = Field(default=2, ge=0, le=100)


class BacktestConfig(ExecutionConfig):
    fast: int = Field(default=20, ge=1, le=500)
    slow: int = Field(default=50, ge=2, le=1000)

    @model_validator(mode="after")
    def check_periods(self) -> Self:
        if self.fast >= self.slow:
            raise ValueError("fast EMA must be shorter than slow EMA")
        return self


@dataclass(frozen=True)
class StrategySpec:
    strategy_id: str
    strategy_version: str
    name: str
    source_type: Literal["marketplace", "custom"]
    instrument: str
    resolution: str
    indicator: str
    entry: str
    exit: str
    sizing: str
    warmup_bars: int


class StrategyRule(Protocol):
    """A run-owned rule consumes closes in order, with the actual filled state."""

    spec: StrategySpec

    def evaluate(self, close: float, invested: bool) -> Side | None: ...

    def checkpoint(self) -> dict[str, Any]: ...

    def restore(self, state: dict[str, Any]) -> None: ...


@dataclass
class EMA:
    period: int
    observations: int = 0
    seed_sum: float = 0.0
    value: float | None = None

    def update(self, close: float) -> float | None:
        """Seed with the mean of the first N closes, then use alpha = 2 / (N+1)."""
        if self.value is None:
            self.observations += 1
            self.seed_sum += close
            if self.observations == self.period:
                self.value = self.seed_sum / self.period
        else:
            self.value += (close - self.value) * (2 / (self.period + 1))
        return self.value


class AlphaTrend:
    def __init__(self, config: BacktestConfig, instrument: str = "BTCUSD") -> None:
        asset = instrument.removesuffix("USD")
        self.spec = StrategySpec(
            strategy_id=f"alpha-trend-{asset.lower()}",
            strategy_version="1.0.0",
            name=f"AlphaTrend {asset}",
            source_type="marketplace",
            instrument=instrument,
            resolution="5m",
            indicator="Fast and slow exponential moving averages of finalized candle closes.",
            entry="Enter long when the fast EMA crosses above the slow EMA while flat.",
            exit="Exit when the fast EMA crosses below the slow EMA while long.",
            sizing="Target a fraction of decision equity, constrained by available cash and costs.",
            warmup_bars=config.slow,
        )
        self.fast = EMA(config.fast)
        self.slow = EMA(config.slow)
        self.previous: float | None = None

    def evaluate(self, close: float, invested: bool) -> Side | None:
        fast, slow = self.fast.update(close), self.slow.update(close)
        if fast is None or slow is None:
            return None
        previous, self.previous = self.previous, fast - slow
        if previous is None:
            return None
        if not invested and previous <= 0 < self.previous:
            return "buy"
        if invested and previous >= 0 > self.previous:
            return "sell"
        return None

    def checkpoint(self) -> dict[str, Any]:
        return {"fast": asdict(self.fast), "slow": asdict(self.slow), "previous": self.previous}

    def restore(self, state: dict[str, Any]) -> None:
        self.fast = EMA(**state["fast"])
        self.slow = EMA(**state["slow"])
        self.previous = state["previous"]


def run_identity(
    dataset: str,
    config: ExecutionConfig,
    *,
    spec: StrategySpec | None = None,
    bounds: tuple[int, int] | None = None,
) -> str:
    """Pin the dataset, complete strategy and execution configuration, and optional range."""
    return integrity(
        [
            EXECUTION_VERSION,
            dataset,
            asdict(spec or AlphaTrend(BacktestConfig.model_validate(config.model_dump())).spec),
            config.model_dump(),
            bounds,
        ]
    )


def fill_price(open_: float, tick: float, side: Side, slippage_bps: float) -> float:
    """Apply adverse slippage and round adversely to the contract's price tick."""
    sign = 1 if side == "buy" else -1
    tick_size = Decimal(str(tick))
    adjusted = Decimal(str(open_)) * (1 + sign * Decimal(str(slippage_bps)) / 10000)
    rounding = ROUND_CEILING if side == "buy" else ROUND_FLOOR
    return float((adjusted / tick_size).to_integral_value(rounding=rounding) * tick_size)


@dataclass
class Account:
    cash: float
    contracts: int = 0
    entry_price: float = 0.0
    realized: float = 0.0
    fees: float = 0.0
    slippage: float = 0.0

    def unrealized(self, close: float, multiplier: float) -> float:
        return self.contracts * multiplier * (close - self.entry_price)

    def size(
        self,
        contract: Contract,
        price: float,
        decision_equity: float,
        allocation: float,
        fee_rate: float,
    ) -> int:
        unit = Decimal(str(price)) * Decimal(str(contract.multiplier)) * contract.lot
        spendable = Decimal(str(self.cash)) / (1 + Decimal(str(fee_rate)))
        target = Decimal(str(allocation)) * Decimal(str(decision_equity))
        lots = int(max(min(spendable, target), Decimal(0)) // unit)
        return lots * contract.lot


@dataclass
class Execution:
    config: ExecutionConfig
    contract: Contract
    account: Account
    signals: list[dict[str, Any]]
    orders: list[dict[str, Any]]
    fills: list[dict[str, Any]]
    trades: list[dict[str, Any]]
    pending: dict[str, Any] | None = None
    entry: dict[str, Any] | None = None
    decision_equity: float = 0.0
    order_count: int = 0

    def fill_pending(self, bar: Candle) -> None:
        """Fill only an order from the preceding close at this bar's open."""
        if self.pending is None:
            return
        order, self.pending = self.pending, None
        side: Side = order["side"]
        account, contract = self.account, self.contract
        multiplier = contract.multiplier
        px = fill_price(bar.open, contract.tick, side, self.config.slippage_bps)
        rate = self.config.fee_bps / 10000
        if px <= 0:
            order["status"] = "rejected_invalid_price"
            return
        size = account.contracts
        if side == "buy":
            size = account.size(contract, px, self.decision_equity, self.config.allocation, rate)
        if "reduce_contracts" in order:
            reduction = order["reduce_contracts"]
            if side != "sell" or not 0 < reduction <= size or reduction % contract.lot:
                order["status"] = "rejected_reduce_only"
                return
            size = reduction
        if size <= 0:
            order["status"] = "rejected_below_lot"
            return
        fee = size * multiplier * px * rate
        slippage = size * multiplier * abs(px - bar.open)
        event = {
            "order_id": order["id"],
            "ts": bar.ts,
            "side": side,
            "price": px,
            "reference_open": bar.open,
            "contracts": size,
            "fee": fee,
            "slippage_cost": slippage,
            "decision_bar_ts": order["decision_bar_ts"],
        }
        if side == "buy":
            account.contracts, account.entry_price, self.entry = size, px, event
        elif self.entry is not None:
            gross = size * multiplier * (px - account.entry_price)
            account.cash += gross
            account.realized += gross
            entry_fee = self.entry["fee"] * size / account.contracts
            self.trades.append(
                {
                    "entry_ts": self.entry["ts"],
                    "exit_ts": bar.ts,
                    "contracts": size,
                    "entry_price": account.entry_price,
                    "exit_price": px,
                    "gross_pnl": gross,
                    "fees": entry_fee + fee,
                    "net_pnl": gross - entry_fee - fee,
                }
            )
            account.contracts -= size
            if account.contracts:
                self.entry = {
                    **self.entry,
                    "fee": self.entry["fee"] - entry_fee,
                    "contracts": account.contracts,
                }
            else:
                account.entry_price, self.entry = 0, None
        account.cash -= fee
        account.fees += fee
        account.slippage += slippage
        order["status"] = "filled"
        self.fills.append(event)

    def signal(self, side: Side, bar: Candle, step: int, equity: float) -> None:
        signal = {"ts": bar.ts + step, "decision_bar_ts": bar.ts, "side": side}
        self.signals.append(signal)
        self.queue(bar.ts + step, bar.ts, side, equity)

    def queue(self, ts: int, decision_bar_ts: int, side: Side, equity: float) -> None:
        self.decision_equity = equity
        self.order_count += 1
        self.pending = {
            "ts": ts,
            "decision_bar_ts": decision_bar_ts,
            "side": side,
            "id": self.order_count,
            "status": "unfilled_no_next_bar",
        }
        self.orders.append(self.pending)

    def observe(
        self,
        bar: Candle,
        step: int,
        previous_equity: float | None,
        rule: StrategyRule | None,
        *,
        allow_signals: bool = True,
    ) -> dict[str, Any]:
        """Apply the open, mark the close, then evaluate without looking ahead."""
        self.fill_pending(bar)
        account = self.account
        unrealized = account.unrealized(bar.close, self.contract.multiplier)
        equity = account.cash + unrealized
        mark = {
            "ts": bar.ts + step,
            "equity": equity,
            "cash_balance": account.cash,
            "realized_pnl": account.realized,
            "unrealized_pnl": unrealized,
            "periodic_return": equity / previous_equity - 1
            if previous_equity is not None and previous_equity > 0
            else None,
            "contracts": account.contracts,
            "close": bar.close,
            "entry_price": account.entry_price,
            "exposure_notional": account.contracts * self.contract.multiplier * bar.close,
        }
        if rule is not None:
            side = rule.evaluate(bar.close, account.contracts > 0)
            if allow_signals and side is not None:
                self.signal(side, bar, step, equity)
        return mark


def performance(
    rows: list[dict[str, Any]],
    execution: Execution,
    step: int,
    drawdown: float,
    exposed: int,
) -> dict[str, float | int | None]:
    account = execution.account
    initial, final = execution.config.initial_capital, rows[-1]["equity"]
    completed = len(execution.trades)
    returns = [float(row["periodic_return"]) for row in rows if row["periodic_return"] is not None]
    deviation = stdev(returns) if len(returns) >= MIN_VOL_RETURNS else None
    periods = sqrt(ANNUAL_DAYS * 86400 / step)
    return {
        "initial_equity": initial,
        "ending_equity": final,
        "net_pnl": final - initial,
        "total_return": final / initial - 1,
        "max_drawdown": drawdown,
        "completed_trades": completed,
        "win_rate": (
            sum(t["net_pnl"] > 0 for t in execution.trades) / completed if completed else None
        ),
        "fees": account.fees,
        "slippage_cost": account.slippage,
        "transaction_costs": account.fees + account.slippage,
        "realized_pnl": account.realized,
        "unrealized_pnl": rows[-1]["unrealized_pnl"],
        "funding_cash_flow": 0,
        "exposure_seconds": exposed * step,
        "exposure_fraction": exposed / len(rows),
        "return_observations": len(returns),
        "annualized_volatility": deviation * periods if deviation is not None else None,
        "sharpe": fmean(returns) / deviation * periods if deviation else None,
        "reconciliation_error": final
        - (initial + account.realized + rows[-1]["unrealized_pnl"] - account.fees),
    }


def execute(
    bars: Sequence[Candle],
    contract: Contract,
    config: ExecutionConfig,
    dataset: str,
    *,
    strategy: StrategyRule | None = None,
) -> dict[str, Any]:
    """Run a long/flat linear perp. Equity = initial + realized + unrealized - fees."""
    rule = strategy or AlphaTrend(BacktestConfig.model_validate(config.model_dump()))
    step = interval(rule.spec.resolution)
    if contract.symbol != rule.spec.instrument or contract.settlement != "USD":
        raise ValueError("incompatible contract")
    if len(bars) <= rule.spec.warmup_bars:
        raise ValueError("insufficient finalized bars for indicator warm-up")
    if any(b.ts - a.ts != step for a, b in pairwise(bars)):
        raise ValueError("backtest needs contiguous finalized candles")
    bounds = bars[0].ts, bars[-1].ts + step
    strategy_metadata = asdict(rule.spec)
    run_id = run_identity(dataset, config, spec=rule.spec, bounds=bounds)
    attribution = {
        "strategy_id": rule.spec.strategy_id,
        "strategy_version": rule.spec.strategy_version,
        "run_id": run_id,
        "execution_mode": EXECUTION_MODE,
        "simulated": True,
    }
    account = Account(config.initial_capital)
    execution = Execution(config, contract, account, [], [], [], [])
    history = []
    peak = config.initial_capital
    drawdown = 0.0
    exposed = 0
    previous_equity: float | None = None
    for bar in bars:
        mark = execution.observe(bar, step, previous_equity, rule)
        equity = float(mark["equity"])
        peak = max(peak, equity)
        drawdown = max(drawdown, 1 - equity / peak)
        exposed += int(account.contracts > 0)
        history.append({**attribution, **mark})
        previous_equity = equity
    return {
        **attribution,
        "strategy": strategy_metadata,
        "dataset_id": dataset,
        "start": bounds[0],
        "end": bounds[1],
        "config": config.model_dump(),
        "instrument": asdict(contract),
        "return_frequency": rule.spec.resolution,
        "return_interval_seconds": step,
        "data_source": SOURCE,
        "funding": "excluded",
        "execution_version": EXECUTION_VERSION,
        "metrics": performance(history, execution, step, drawdown, exposed),
        "signals": [{**attribution, **item} for item in execution.signals],
        "orders": [{**attribution, **item} for item in execution.orders],
        "fills": [{**attribution, **item} for item in execution.fills],
        "trades": [{**attribution, **item} for item in execution.trades],
        "equity": history,
    }
