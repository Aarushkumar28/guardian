"""Read-only live market clock for the shared paper ledger."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import APIRouter
from websockets.exceptions import WebSocketException

from guardian_api.desk import DeskError, identifier
from guardian_api.historical_paper import PaperDesk, current_session, session_view
from guardian_api.market_data import Candle, HistoryError, HistoryReader, contract_from_payload
from guardian_api.paper_storage import LIVE_MODE, STEP
from guardian_api.unified_paper import assess, read_book
from guardian_delta.history import DELTA_INDIA, DeltaHistory, DeltaReadError
from guardian_delta.live import (
    DELTA_PUBLIC_SOCKET,
    FRESH_SECONDS,
    SYMBOLS,
    WORKSPACE_SYMBOLS,
    CandleProgress,
    PublicQuotes,
    candle_update,
    subscribed_candles,
)

__all__ = [
    "PUBLICATION_GRACE",
    "SYMBOLS",
    "WORKSPACE_SYMBOLS",
    "DeltaReadError",
    "LiveFeed",
    "live_paper_router",
    "public_history",
]

PUBLICATION_GRACE = 5
BATCH_BARS = 120
RETRY_SECONDS = 5
CHART_BARS = 288
INITIAL_HISTORY_BARS = 288


def completed_page(reader: HistoryReader, symbol: str, start: int, end: int) -> dict[int, Candle]:
    candles: dict[int, Candle] = {}
    for raw in reader.page(symbol, "5m", start, end):
        bar = Candle.from_payload(raw)
        if not start <= bar.ts < end or bar.ts % STEP:
            raise HistoryError("unexpected live REST candle timestamp")
        if bar.ts in candles and candles[bar.ts] != bar:
            raise HistoryError("conflicting live REST duplicate")
        candles[bar.ts] = bar
    return candles


@contextmanager
def public_history(*, attempts: int) -> Iterator[HistoryReader]:
    """Open a public Delta reader with the retry budget appropriate to its caller."""
    with httpx.Client(base_url=DELTA_INDIA, timeout=10) as http:
        yield DeltaHistory(http, attempts=attempts)


class LiveFeed:
    def __init__(
        self,
        paper: PaperDesk,
        *,
        enabled: bool,
        reader: HistoryReader | None = None,
        clock: Callable[[], float] = time.time,
        symbols: tuple[str, ...] | None = None,
        history_bars: int | None = None,
        workspace: bool = False,
        auto_start: bool = False,
    ) -> None:
        self.paper = paper
        self.enabled = enabled
        self.auto_start = auto_start
        self.reader = reader
        self.clock = clock
        self.symbols = symbols or (WORKSPACE_SYMBOLS if workspace else SYMBOLS)
        self.quotes = PublicQuotes(self.symbols)
        self.history_bars = (
            history_bars if history_bars is not None else INITIAL_HISTORY_BARS if workspace else 0
        )
        self.execution_lock: AbstractContextManager[Any] = nullcontext()
        self.execution_halted: Callable[[], bool] = lambda: False

    @contextmanager
    def history(self) -> Iterator[HistoryReader]:
        if self.reader is not None:
            yield self.reader
        else:
            with httpx.Client(base_url=DELTA_INDIA, timeout=8) as http:
                yield DeltaHistory(http, attempts=1)

    def start(self) -> dict[str, Any]:
        if not self.enabled:
            raise DeskError(409, "live_paper_disabled")
        session = self.paper.session()
        if session is not None and session["execution_mode"] == LIVE_MODE:
            return session
        try:
            with self.history() as reader:
                contracts = {
                    symbol: contract_from_payload(reader.product(symbol), symbol)
                    for symbol in self.symbols
                }
        except (DeltaReadError, HistoryError) as exc:
            raise DeskError(503, "live_market_data_unavailable") from exc
        return self.paper.open_live(contracts, int(self.clock()), history_bars=self.history_bars)

    def market_snapshot(self) -> dict[str, Any]:
        """Read the chart and the execution clock under one ledger snapshot."""
        with self.paper.store.open() as db:
            row = current_session(db)
            session = session_view(row) if row and row["execution_mode"] == LIVE_MODE else None
            state = self._status(db)
            symbols = session["instrument_ids"] if session else self.symbols
            series: dict[str, list[dict[str, Any]]] = {symbol: [] for symbol in symbols}
            bars: dict[str, list[dict[str, Any]]] = {symbol: [] for symbol in symbols}
            as_of = None
            prices: dict[str, float] = {}
            if session and session["market"]:
                as_of = session["cursor"]
                prices = {symbol: bar["close"] for symbol, bar in session["market"].items()}
                rows = db.execute(
                    """SELECT symbol, ts, body FROM paper_live_candles
                       WHERE session_id=? AND ts>=? AND ts<? ORDER BY ts""",
                    (session["id"], as_of - CHART_BARS * STEP, as_of),
                )
                for candle in rows:
                    bar = json.loads(candle["body"])
                    bars[candle["symbol"]].append(
                        {
                            "time": candle["ts"],
                            **{key: bar[key] for key in ("open", "high", "low", "close")},
                        }
                    )
                    series[candle["symbol"]].append(
                        {"ts": candle["ts"] + STEP, "value": bar["close"]}
                    )
            return {
                **state,
                "as_of": as_of,
                "source": "delta_india_finalized_traded_candles",
                "prices": prices,
                "series": series,
                "bars": bars,
            }

    def valuation(self) -> dict[str, Any]:
        """Mark open linear positions at fresh Delta marks against one ledger revision."""
        now = self.clock()
        with self.paper.store.open() as db:
            book = read_book(db, int(now))
            quotes = self.quotes.snapshot(now)
        result: dict[str, Any] = {
            "simulated": True,
            "source": "delta_india_exchange_marks",
            "session_id": book.session["id"] if book.session else None,
            "ledger_revision": book.revision,
            "available": False,
        }
        if not self.enabled or book.session is None or book.session["execution_mode"] != LIVE_MODE:
            return {**result, "session_id": None, "reason": "live_session_required"}
        if book.market is None or book.unavailable:
            return {**result, "reason": book.unavailable or "paper_market_waiting"}
        symbols = {p.instrument.symbol for p in book.positions}
        marks = {s: quotes.get(s, {}).get("mark") for s in sorted(symbols)}
        if any(m is None for m in marks.values()):
            return {**result, "reason": "waiting_for_fresh_exchange_marks"}
        spot = dict(book.market.spot)
        change = 0.0
        gross = 0.0
        for position in book.positions:
            symbol = position.instrument.symbol
            mark = marks[symbol]
            assert mark is not None
            price = mark["value"]
            underlying = position.instrument.underlying
            units = position.size * position.instrument.multiplier
            change += units * (price - book.market.spot[underlying])
            gross += abs(units * price)
            spot[underlying] = price
        timestamps = [m["timestamp_us"] for m in marks.values() if m is not None]
        latest = int(max(timestamps)) if timestamps else book.session["cursor"] * 1_000_000
        current = book.market.model_copy(
            update={"ts": datetime.fromtimestamp(latest / 1_000_000, UTC), "spot": spot}
        )
        es = (
            assess(replace(book, market=current), book.positions).report.es95
            if book.positions
            else 0.0
        )
        return {
            **result,
            "available": True,
            "market_timestamp_us": latest,
            "marks": marks,
            "snapshot_id": identifier("exchange-marks", book.revision, marks),
            "equity": book.account["equity"] + change,
            "unrealized_pnl": book.account["unrealized_pnl"] + change,
            "gross_exposure": gross,
            "es95": es,
        }

    def status(self) -> dict[str, Any]:
        with self.paper.store.open() as db:
            return self._status(db)

    def _status(self, db: sqlite3.Connection) -> dict[str, Any]:
        session = current_session(db)
        live = session is not None and session["execution_mode"] == LIVE_MODE
        row = (
            db.execute(
                "SELECT * FROM paper_live_feed WHERE session_id=?", (session["id"],)
            ).fetchone()
            if live and session is not None
            else None
        )
        return {
            "simulated": True,
            "enabled": self.enabled,
            "state": "disabled" if not self.enabled else (row["state"] if row else "idle"),
            "session_id": row["session_id"] if row else None,
            "market_socket": DELTA_PUBLIC_SOCKET,
            "last_confirmed_boundary": row["boundary"] if row else None,
            "missing_candle_open": row["gap_ts"] if row else None,
        }

    def set_state(self, session_id: str, state: str) -> None:
        with self.paper.store.open(write=True) as db:
            session = current_session(db)
            if session is not None and session["id"] == session_id:
                db.execute(
                    "UPDATE paper_live_feed SET state=? WHERE session_id=?", (state, session_id)
                )

    def synchronize(self, session_id: str, progress: CandleProgress) -> bool:
        """Backfill and commit the contiguous prefix after all session symbols advance."""
        session = self.paper.session()
        if not self.enabled or session is None or session["id"] != session_id:
            return False
        symbols = session["instrument_ids"]
        now = int(self.clock())
        boundary = progress.boundary
        if boundary is None or not progress.fresh(now):
            return True
        cutoff = min(boundary, (now - PUBLICATION_GRACE) // STEP * STEP)
        cursor = session["cursor"]
        end = min(cutoff, cursor + BATCH_BARS * STEP)
        pairs: list[dict[str, Candle]] = []
        gap = None
        if cursor < end:
            try:
                with self.history() as reader:
                    tapes = {
                        symbol: completed_page(reader, symbol, cursor, end) for symbol in symbols
                    }
            except (DeltaReadError, HistoryError):
                self.set_state(session_id, "data_unavailable")
                return True
            for ts in range(cursor, end, STEP):
                if any(ts not in tapes[symbol] for symbol in symbols):
                    gap = ts
                    break
                pairs.append({symbol: tapes[symbol][ts] for symbol in symbols})
        with self.execution_lock:
            self.paper.commit_live(
                session_id,
                cursor,
                cutoff,
                pairs,
                int(self.clock()),
                gap,
                halted=self.execution_halted(),
            )
        return True

    async def connection(self, session_id: str) -> None:
        session = await asyncio.to_thread(self.paper.session)
        if session is None or session["id"] != session_id:
            return
        symbols = tuple(session["instrument_ids"])
        progress = CandleProgress(symbols=symbols)
        socket_context = subscribed_candles() if symbols == SYMBOLS else subscribed_candles(symbols)
        async with socket_context as socket:
            opened = int(self.clock())
            next_check = 0.0
            while True:
                async with asyncio.timeout(FRESH_SECONDS):
                    raw = await socket.recv()
                try:
                    message = json.loads(raw)
                except (ValueError, UnicodeError):
                    message = None
                self.quotes.observe(message)
                sample = candle_update(message)
                if sample is not None:
                    progress.observe(sample)
                now = int(self.clock())
                if now - opened >= FRESH_SECONDS and not progress.fresh(now):
                    raise TimeoutError("Delta candle progress is stale")
                monotonic = time.monotonic()
                if monotonic >= next_check:
                    next_check = monotonic + RETRY_SECONDS
                    if not await asyncio.to_thread(self.synchronize, session_id, progress):
                        return

    async def run(self) -> None:
        delay = float(RETRY_SECONDS)
        while self.enabled:
            session = await asyncio.to_thread(self.paper.session)
            if self.auto_start and (session is None or session["execution_mode"] != LIVE_MODE):
                try:
                    session = await asyncio.to_thread(self.start)
                except DeskError:
                    await asyncio.sleep(delay)
                    delay = min(60.0, delay * 2)
                    continue
            if session is not None and session["execution_mode"] == LIVE_MODE:
                key = session["id"]
                opened = time.monotonic()
                try:
                    await self.connection(key)
                    delay = float(RETRY_SECONDS)
                except (TimeoutError, OSError, WebSocketException):
                    self.quotes.clear()
                    await asyncio.to_thread(self.set_state, key, "reconnecting")
                    if time.monotonic() - opened >= FRESH_SECONDS:
                        delay = float(RETRY_SECONDS)
                    await asyncio.sleep(delay)
                    delay = min(60.0, delay * 2)
                    continue
            await asyncio.sleep(RETRY_SECONDS)


def live_paper_router(feed: LiveFeed) -> APIRouter:
    router = APIRouter(prefix="/live-paper", tags=["Live market paper execution"])

    @router.get("/quotes")
    def quotes() -> dict[str, Any]:
        return {
            "simulated": True,
            "source": "delta_india_public_socket",
            "symbols": feed.quotes.snapshot(feed.clock()),
        }

    router.get("/valuation")(feed.valuation)
    router.get("/status")(feed.status)
    router.get("/market")(feed.market_snapshot)
    router.post("/session")(feed.start)
    return router
