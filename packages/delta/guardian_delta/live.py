"""Public Delta India candle progress. Socket updates are never finalized OHLC."""

from __future__ import annotations

import json
import math
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from threading import Lock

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


class PublicQuotes:
    """Bounded per-field observations. Execution only consumes finalized candles."""

    def __init__(self, symbols: tuple[str, ...]) -> None:
        self.symbols = symbols
        self.lock = Lock()
        self.latest: dict[tuple[str, str], tuple[int, float]] = {}

    def clear(self) -> None:
        with self.lock:
            self.latest.clear()

    def observe(self, message: object) -> None:
        if not isinstance(message, dict) or message.get("sy") not in self.symbols:
            return
        symbol = str(message["sy"])
        channel = message.get("type")
        ts = message.get("ts")
        fields: dict[str, object] = {}
        if channel == "trades":
            ts = message.get("t")
            fields["last_trade"] = message.get("p")
        elif channel == "funding_rate":
            fields["funding_rate"] = message.get("fr")
        elif channel == CHANNEL:
            if candle_update(message) is not None:
                fields.update(
                    {
                        f"forming_{field}": message.get(key)
                        for field, key in (
                            ("open", "o"),
                            ("high", "h"),
                            ("low", "l"),
                            ("close", "c"),
                        )
                    }
                )
            fields["forming_volume"] = message.get("v")
        elif channel == "ticker" and isinstance(message.get("d"), list):
            for row in message["d"]:
                if isinstance(row, dict) and row.get("s") == symbol:
                    fields["mark"] = row.get("m")
                    q = row.get("q")
                    if isinstance(q, list) and len(q) >= 3:
                        fields.update(ask=q[0], bid=q[2])
        if type(ts) is not int or ts <= 0:
            return
        with self.lock:
            for field, raw in fields.items():
                if type(raw) not in (str, int, float):
                    continue
                try:
                    value = float(str(raw))
                except ValueError:
                    continue
                if not math.isfinite(value) or (
                    field != "funding_rate"
                    and (value < 0 or (value == 0 and field != "forming_volume"))
                ):
                    continue
                key = (symbol, field)
                if key not in self.latest or self.latest[key][0] < ts:
                    self.latest[key] = (ts, value)

    def snapshot(self, now: float) -> dict[str, dict[str, dict[str, float]]]:
        result: dict[str, dict[str, dict[str, float]]] = {s: {} for s in self.symbols}
        with self.lock:
            for (symbol, field), (ts, value) in self.latest.items():
                if -2 <= now - ts / MICROSECONDS <= FRESH_SECONDS:
                    result[symbol][field] = {"timestamp_us": ts, "value": value}
        return result


@asynccontextmanager
async def subscribed_candles(symbols: tuple[str, ...] = SYMBOLS) -> AsyncIterator[ClientConnection]:
    async with connect(
        DELTA_PUBLIC_SOCKET, open_timeout=10, close_timeout=3, ping_interval=15, max_size=65_536
    ) as socket:
        await socket.send(
            json.dumps(
                {
                    "type": "subscribe",
                    "payload": {
                        "channels": [
                            {"name": name, "symbols": list(symbols)}
                            for name in (CHANNEL, "trades", "ticker", "funding_rate")
                        ]
                    },
                }
            )
        )
        yield socket
