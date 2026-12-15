"""Normalized candle data and persistent local history for backtests."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, Self

SOURCE = "delta_exchange_india:production:traded"
SCHEMA_VERSION = 1


class HistoryError(ValueError):
    """Invalid market data or unavailable historical endpoint."""


def candle_time(text: str) -> int:
    """Convert explicit offset ISO 8601 into whole UTC Unix seconds."""
    value = datetime.fromisoformat(text)
    if value.utcoffset() is None or value.microsecond:
        raise HistoryError("specify a timezone and whole seconds")
    return int(value.timestamp())


def interval(resolution: str) -> int:
    """Supported fixed Delta intervals, anchored to UTC day boundaries."""
    match resolution:
        case "1m" | "3m" | "5m" | "15m" | "30m":
            return int(resolution[:-1]) * 60
        case "1h" | "2h" | "4h" | "6h":
            return int(resolution[:-1]) * 3600
        case "1d":
            return 86400
        case _:
            raise HistoryError("unsupported candle resolution")


def integrity(value: object) -> str:
    """Hash canonical JSON for deterministic immutable identities."""
    body = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(body.encode()).hexdigest()


@dataclass(frozen=True)
class HistoryWindow:
    symbol: str
    resolution: str
    start: int
    end: int

    def __post_init__(self) -> None:
        step = interval(self.resolution)
        if self.symbol not in ("BTCUSD", "ETHUSD"):
            raise HistoryError("instrument must be BTCUSD or ETHUSD")
        if self.start < 0 or self.start >= self.end or self.start % step or self.end % step:
            raise HistoryError("use a positive range aligned to UTC candle boundaries")


@dataclass(frozen=True)
class Candle:
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float | None

    def __post_init__(self) -> None:
        prices = self.open, self.high, self.low, self.close
        if (
            any(not math.isfinite(p) or p <= 0 for p in prices)
            or self.high < max(prices)
            or self.low > min(prices)
        ):
            raise HistoryError("invalid OHLC")
        if self.volume is not None and (not math.isfinite(self.volume) or self.volume < 0):
            raise HistoryError("invalid volume")

    @classmethod
    def from_payload(cls, row: object) -> Self:
        if not isinstance(row, dict) or type(row.get("time")) is not int:
            raise HistoryError("invalid UTC Unix-second candle timestamp")
        try:
            prices = [row[name] for name in ("open", "high", "low", "close")]
            volume = row.get("volume")
            if any(type(p) not in (str, int, float) for p in prices):
                raise TypeError
            if volume is not None and type(volume) not in (str, int, float):
                raise TypeError
            open_, high, low, close = (float(p) for p in prices)
            amount = float(volume) if volume is not None else None
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise HistoryError("invalid OHLC or volume value") from exc
        return cls(row["time"], open_, high, low, close, amount)

    def values(self) -> tuple[int, float, float, float, float, float | None]:
        return self.ts, self.open, self.high, self.low, self.close, self.volume


@dataclass(frozen=True)
class Contract:
    symbol: str
    product_id: int
    underlying: str
    settlement: str
    multiplier: float
    tick: float
    lot: int = 1

    def __post_init__(self) -> None:
        if not all(math.isfinite(v) and v > 0 for v in (self.multiplier, self.tick, self.lot)):
            raise HistoryError("invalid contract multiplier, tick or lot")


class HistoryReader(Protocol):
    """Read-only input for the importer. The API does not construct a reader."""

    page_size: int
    source_endpoint: str

    def product(self, symbol: str) -> object: ...

    def page(self, symbol: str, resolution: str, start: int, stop: int) -> list[object]: ...


def contract_from_payload(body: object, symbol: str) -> Contract:
    """Validate metadata for a USD-settled linear perpetual."""
    try:
        if not isinstance(body, dict):
            raise HistoryError("expected product metadata")
        if (
            body["symbol"] != symbol
            or body["contract_type"] != "perpetual_futures"
            or body["notional_type"] != "vanilla"
            or body["quoting_asset"]["symbol"] != "USD"
            or body["settling_asset"]["symbol"] != "USD"
            or body["contract_unit_currency"] != symbol.removesuffix("USD")
        ):
            raise HistoryError("expected a USD-settled linear perpetual")
        return Contract(
            symbol,
            int(body["id"]),
            body["contract_unit_currency"],
            body["settling_asset"]["symbol"],
            float(body["contract_value"]),
            float(body["tick_size"]),
        )
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise HistoryError(f"invalid linear perpetual metadata for {symbol}") from exc


def missing_ranges(
    start: int,
    end: int,
    step: int,
    timestamps: Iterable[int],
) -> list[tuple[int, int]]:
    """Coalesce absent intervals into UTC half-open ranges."""
    cursor = start
    gaps = []
    for ts in timestamps:
        if ts > cursor:
            gaps.append((cursor, ts))
        cursor = ts + step
    if cursor < end:
        gaps.append((cursor, end))
    return gaps


@dataclass(frozen=True)
class IngestionReport:
    id: str
    contract: Contract
    request: HistoryWindow
    source_endpoint: str
    finalized_end: int
    retrieved_at: str
    expected: int
    observations: int
    actual_start: int | None
    actual_end: int | None
    missing: list[tuple[int, int]]
    duplicates: int
    validation_failures: int
    validation_examples: list[str]
    incomplete_excluded: int
    inserted: int
    requests: int

    def dataset(self) -> dict[str, Any]:
        payload = asdict(self)
        del payload["inserted"]
        del payload["requests"]
        payload["missing"] = [list(gap) for gap in self.missing]
        return {
            **payload,
            "schema_version": SCHEMA_VERSION,
            "exchange": "Delta Exchange India",
            "market_environment": "production",
            "provenance": "observed_traded_ohlcv",
            "source": SOURCE,
            "finalized": True,
            "simulated": False,
            "dataset_checksum": self.id,
        }


def dataset_identity(
    contract: Contract,
    request: HistoryWindow,
    finalized_end: int,
    bars: Sequence[Candle],
) -> str:
    return integrity(
        [
            SCHEMA_VERSION,
            SOURCE,
            asdict(contract),
            asdict(request),
            finalized_end,
            [bar.values() for bar in bars],
        ]
    )


class MarketStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        if read_only:
            return sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
        return sqlite3.connect(self.path, timeout=15)

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS candles (
                    source TEXT NOT NULL, symbol TEXT NOT NULL, resolution TEXT NOT NULL,
                    ts INTEGER NOT NULL, open REAL NOT NULL, high REAL NOT NULL,
                    low REAL NOT NULL, close REAL NOT NULL, volume REAL,
                    retrieved_at TEXT NOT NULL, finalized INTEGER NOT NULL CHECK (finalized = 1),
                    PRIMARY KEY (source, symbol, resolution, ts)
                ) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS datasets (
                    id TEXT PRIMARY KEY, symbol TEXT NOT NULL, resolution TEXT NOT NULL,
                    retrieved_at TEXT NOT NULL, body TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS dataset_listing ON datasets (symbol, resolution);
                CREATE TABLE IF NOT EXISTS backtests (
                    id TEXT PRIMARY KEY, body BLOB NOT NULL
                );
            """)

    def bars(self, window: HistoryWindow, *, end: int | None = None) -> list[Candle]:
        if not self.path.is_file():
            return []
        with closing(self.connect(read_only=True)) as db:
            return self.read_bars(db, window, end if end is not None else window.end)

    @staticmethod
    def read_bars(db: sqlite3.Connection, window: HistoryWindow, end: int) -> list[Candle]:
        rows = db.execute(
            """SELECT ts, open, high, low, close, volume FROM candles
               WHERE source=? AND symbol=? AND resolution=? AND ts>=? AND ts<? ORDER BY ts""",
            (SOURCE, window.symbol, window.resolution, window.start, end),
        )
        return [Candle(*row) for row in rows]

    def dataset(self, dataset_id: str) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        with closing(self.connect(read_only=True)) as db:
            row = db.execute("SELECT body FROM datasets WHERE id=?", (dataset_id,)).fetchone()
        if row:
            data: dict[str, Any] = json.loads(row[0])
            return data
        return None

    def datasets(self, symbol: str, resolution: str) -> Iterator[dict[str, Any]]:
        if self.path.is_file():
            with closing(self.connect(read_only=True)) as db:
                for (body,) in db.execute(
                    """SELECT body FROM datasets WHERE symbol=? AND resolution=?
                       ORDER BY retrieved_at DESC, id DESC""",
                    (symbol, resolution),
                ):
                    yield json.loads(body)


def ingest(
    delta: HistoryReader,
    store: MarketStore,
    request: HistoryWindow,
    *,
    now: datetime,
    incremental: bool = False,
) -> IngestionReport:
    """Publish validated finalized rows and a manifest in one SQLite transaction."""
    if now.utcoffset() is None:
        raise HistoryError("retrieval clock must be timezone aware")
    step = interval(request.resolution)
    clock_end = int(now.timestamp()) // step * step
    end = max(request.start, min(clock_end, request.end))
    retrieved = now.astimezone(UTC).isoformat()
    contract = contract_from_payload(delta.product(request.symbol), request.symbol)
    store.initialize()
    present = store.bars(request, end=end) if incremental else []
    pending = missing_ranges(request.start, end, step, (c.ts for c in present))
    incoming: dict[int, Candle] = {}
    disputed: set[int] = set()
    duplicates = requests = failures = 0
    examples: list[str] = []

    def reject(reason: str) -> None:
        nonlocal failures
        failures += 1
        if len(examples) < 10:
            examples.append(reason)

    for left, right in pending:
        for start in range(left, right, delta.page_size * step):
            stop = min(start + delta.page_size * step, right)
            rows = delta.page(request.symbol, request.resolution, start, stop)
            requests += 1
            for raw in rows:
                try:
                    bar = Candle.from_payload(raw)
                    if end <= bar.ts < request.end and bar.ts % step == 0:
                        continue
                    if not start <= bar.ts < stop or bar.ts % step:
                        raise HistoryError(f"timestamp {bar.ts} outside the page or not aligned")
                    if bar.ts in disputed:
                        duplicates += 1
                    elif bar.ts in incoming:
                        duplicates += 1
                        if incoming[bar.ts] != bar:
                            reject(f"conflicting duplicate at {bar.ts}")
                            disputed.add(bar.ts)
                            del incoming[bar.ts]
                    else:
                        incoming[bar.ts] = bar
                except HistoryError as exc:
                    reject(str(exc))

    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        stored = {bar.ts: bar for bar in store.read_bars(db, request, end)}
        inserted = 0
        for bar in incoming.values():
            earlier = stored.get(bar.ts)
            if earlier is not None:
                if earlier != bar:
                    reject(f"published candle differs at {bar.ts}")
                continue
            db.execute(
                "INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
                (SOURCE, request.symbol, request.resolution, *bar.values(), retrieved),
            )
            stored[bar.ts] = bar
            inserted += 1
        bars = sorted(stored.values(), key=lambda bar: bar.ts)
        checksum = dataset_identity(contract, request, end, bars)
        manifest_id = integrity([checksum, duplicates, failures, examples])
        report = IngestionReport(
            manifest_id,
            contract,
            request,
            delta.source_endpoint,
            end,
            retrieved,
            (end - request.start) // step,
            len(bars),
            bars[0].ts if bars else None,
            bars[-1].ts + step if bars else None,
            missing_ranges(request.start, end, step, (bar.ts for bar in bars)),
            duplicates,
            failures,
            examples,
            (request.end - end) // step,
            inserted,
            requests,
        )
        payload = report.dataset()
        db.execute(
            "INSERT OR IGNORE INTO datasets VALUES (?, ?, ?, ?, ?)",
            (report.id, request.symbol, request.resolution, retrieved, json.dumps(payload)),
        )
    return report
