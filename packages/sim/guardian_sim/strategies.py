"""Simulated black-box fills and mark-to-market accounting; no risk decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
from numpy.typing import NDArray

from guardian_risk.bs import bs_price
from guardian_risk.models import Fill, Instrument, InstrumentKind, MarketState, Position, Side


def mark(instrument: Instrument, market: MarketState) -> float:
    """Value = Black-Scholes premium for options; spot for linear perps."""
    spot = market.spot[instrument.underlying]
    if instrument.kind == InstrumentKind.PERP:
        return spot
    assert instrument.expiry is not None and instrument.strike is not None
    tau = max((instrument.expiry - market.ts).total_seconds(), 0) / (365 * 86400)
    return float(
        bs_price(
            spot,
            instrument.strike,
            tau,
            sigma=market.atm_iv[instrument.underlying],
            rate=market.rate,
            kind=instrument.kind.value,
        )
    )


@dataclass
class StrategySimulation:
    """Explicit mutable account; equity = cash + sum(size * mark * multiplier)."""

    positions: list[Position] = field(default_factory=list)
    fills: list[Fill] = field(default_factory=list)
    cash: dict[str, float] = field(default_factory=dict)
    last_day: int = -1
    simulated: bool = True

    def _trade(
        self, strategy: str | None, instrument: Instrument, size: float, market: MarketState
    ) -> None:
        key = strategy or "MANUAL"
        mid = mark(instrument, market)
        price = max(mid * (1 + np.sign(size) * 0.0002), 1e-12)
        fee = abs(size) * market.spot[instrument.underlying] * instrument.multiplier * 0.0005
        number = len(self.fills)
        fill = Fill(
            id=f"sim-{number}",
            client_order_id=f"sim-{number}",
            ts=market.ts,
            strategy_id=strategy,
            instrument=instrument,
            side=Side.BUY if size > 0 else Side.SELL,
            size=abs(size),
            price=price,
            fee=fee,
        )
        self.fills.append(fill)
        self.cash[key] = self.cash.get(key, 0) - size * price * instrument.multiplier - fee
        matching = next(
            (p for p in self.positions if p.strategy_id == strategy and p.instrument == instrument),
            None,
        )
        if matching is None:
            self.positions.append(
                Position(strategy_id=strategy, instrument=instrument, size=size, avg_price=price)
            )
        else:
            matching.size += size
        self.positions = [p for p in self.positions if abs(p.size) > 1e-12]

    def _close(self, strategy: str, market: MarketState) -> None:
        for position in list(self.positions):
            if position.strategy_id == strategy:
                self._trade(strategy, position.instrument, -position.size, market)

    def _strangle(
        self,
        strategy: str,
        underlying: str,
        size: float,
        width: float,
        tenor: int,
        market: MarketState,
    ) -> None:
        expiry = market.ts + timedelta(days=tenor)
        for kind, factor in ((InstrumentKind.CALL, 1 + width), (InstrumentKind.PUT, 1 - width)):
            strike = market.spot[underlying] * factor
            instrument = Instrument(
                symbol=f"{strategy}-{market.ts.isoformat()}-{kind}",
                underlying=underlying,
                kind=kind,
                strike=strike,
                expiry=expiry,
            )
            self._trade(strategy, instrument, -size, market)

    def step(
        self, market: MarketState, day: int, calendar_day: date, past_returns: NDArray[np.float64]
    ) -> None:
        """Roll at first tick only; trend signal uses observations strictly before day."""
        if day == self.last_day:
            self._ensure_life(market)
            return
        if day < self.last_day:
            raise ValueError("strategy simulation cannot run backwards; rebuild to seek")
        self.last_day = day
        if day == 0:
            self._trade(
                None,
                Instrument(symbol="BTC-PERP", underlying="BTC", kind=InstrumentKind.PERP),
                0.1,
                market,
            )
        self._close("A", market)
        self._strangle("A", "BTC", 0.5, 0.05, 7, market)
        if day % 3 == 0:
            self._close("C", market)
            self._strangle("C", "BTC", 0.4, 0.03, 10, market)
        if calendar_day.weekday() == 0:
            self._close("B", market)
        if calendar_day.weekday() == 4:
            self._close("B", market)
            self._strangle("B", "ETH", 12, 0.07, 5, market)
        if day % 7 == 0:
            self._close("E", market)
            self._strangle("E", "BTC", -0.4, 0.03, 14, market)
        self._close("D", market)
        if len(past_returns):
            size = float(np.sign(np.sum(past_returns[-3:]))) * 50_000 / market.spot["BTC"]
            if size:
                self._trade(
                    "D",
                    Instrument(symbol="BTC-PERP", underlying="BTC", kind=InstrumentKind.PERP),
                    size,
                    market,
                )

        self._ensure_life(market)

    def _ensure_life(self, market: MarketState) -> None:
        """Atomic roll if life < two-day horizon plus one six-hour tick margin."""
        specs = {
            "A": ("BTC", 0.5, 0.05, 7),
            "B": ("ETH", 12.0, 0.07, 5),
            "C": ("BTC", 0.4, 0.03, 10),
            "E": ("BTC", -0.4, 0.03, 14),
        }
        for strategy, (underlying, size, width, tenor) in specs.items():
            legs = [p for p in self.positions if p.strategy_id == strategy]
            if any(
                p.instrument.expiry is not None
                and (p.instrument.expiry - market.ts).total_seconds() / 86400 < 2.25
                for p in legs
            ):
                self._close(strategy, market)
                self._strangle(strategy, underlying, size, width, tenor, market)

    def equity(self, market: MarketState) -> dict[str, float]:
        """Net liquidation value, including every fill fee and slippage."""
        values = {key: self.cash.get(key, 0.0) for key in ("A", "B", "C", "D", "E", "MANUAL")}
        for position in self.positions:
            key = position.strategy_id or "MANUAL"
            values[key] += (
                position.size * mark(position.instrument, market) * position.instrument.multiplier
            )
        return values
