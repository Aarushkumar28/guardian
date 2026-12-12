"""Public Delta India candle progress. Socket updates are never finalized OHLC."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from websockets.asyncio.client import ClientConnection, connect

DELTA_PUBLIC_SOCKET = "wss://public-socket.india.delta.exchange"
SYMBOLS = ("BTCUSD", "ETHUSD")
WORKSPACE_SYMBOLS = (*SYMBOLS, "SOLUSD", "XRPUSD")
CHANNEL = "candlestick_5m"
STEP = 300
FRESH_SECONDS = 30
MICROSECONDS = 1_000_000


@dataclass(frozen=True)
class CandleUpdate:
    symbol: str
    start: int
    published: int


def candle_update(body: object) -> CandleUpdate | None:
    if not isinstance(body, dict) or body.get("type") != CHANNEL or body.get("res") != "5m":
        return None
    symbol, start, published = body.get("sy"), body.get("cst"), body.get("ts")
    if (
        symbol not in WORKSPACE_SYMBOLS
        or type(start) is not int
        or type(published) is not int
        or start <= 0
        or start % (STEP * MICROSECONDS)
        or not start <= published < start + STEP * MICROSECONDS
    ):
        return None
    return CandleUpdate(symbol, start // MICROSECONDS, published // MICROSECONDS)


@dataclass
class CandleProgress:
    latest: dict[str, CandleUpdate] = field(default_factory=dict)
    symbols: tuple[str, ...] = SYMBOLS

    def observe(self, update: CandleUpdate) -> None:
        previous = self.latest.get(update.symbol)
        if previous is None or update.published > previous.published:
            self.latest[update.symbol] = update

    @property
    def boundary(self) -> int | None:
        if not all(symbol in self.latest for symbol in self.symbols):
            return None
        return min(self.latest[symbol].start for symbol in self.symbols)

    def fresh(self, now: int) -> bool:
        return self.boundary is not None and all(
            -2 <= now - self.latest[symbol].published <= FRESH_SECONDS for symbol in self.symbols
        )


@asynccontextmanager
async def subscribed_candles(symbols: tuple[str, ...] = SYMBOLS) -> AsyncIterator[ClientConnection]:
    async with connect(
        DELTA_PUBLIC_SOCKET, open_timeout=10, close_timeout=3, ping_interval=15, max_size=65_536
    ) as socket:
        await socket.send(
            json.dumps(
                {
                    "type": "subscribe",
                    "payload": {"channels": [{"name": CHANNEL, "symbols": list(symbols)}]},
                }
            )
        )
        yield socket
