"""Private testnet approvals, risk revalidation, and exchange reconciliation."""

import hashlib
import json
import math
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import ROUND_DOWN, ROUND_UP, Decimal
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import Field, model_validator

from guardian_api.contracts import RequestModel
from guardian_api.custom_store import saved_rule
from guardian_api.decision_explorer import DecisionInput, evaluate
from guardian_api.delta_demo import DeltaDemo, authorize_demo
from guardian_api.desk import DeskError
from guardian_api.historical_paper import PaperDesk
from guardian_api.market_data import Contract, HistoryError, contract_from_payload
from guardian_api.paper_storage import dump
from guardian_api.settings import Settings
from guardian_api.strategy_registry import strategy_ids
from guardian_api.unified_paper import PaperBook, assess, instrument
from guardian_risk.models import MarketState, Position

Symbol = Literal["BTCUSD", "ETHUSD"]
Side = Literal["buy", "sell"]
SYMBOLS: tuple[Symbol, ...] = ("BTCUSD", "ETHUSD")
TERMINAL = {"closed", "cancelled"}
QUOTE_SECONDS = 60
IOC_QUOTE_SECONDS = 180
MAX_MARK_AGE_SECONDS = 30


class Intent(RequestModel):
    symbol: Symbol
    side: Side
    contracts: int = Field(ge=1, le=1_000_000, strict=True)
    loss_limit: float = Field(gt=0, allow_inf_nan=False)
    concentration_limit: float = Field(gt=0, le=100, allow_inf_nan=False)
    reduce_only: bool = False
    immediate_or_cancel: bool = False
    strategy_id: str | None = Field(default=None, max_length=80)
    strategy_version: str | None = Field(default=None, max_length=30)

    @model_validator(mode="after")
    def valid_source(self) -> Self:
        if self.strategy_version and not self.strategy_id:
            raise ValueError("strategy version requires a strategy ID")
        return self


class Approval(RequestModel):
    approved: Literal[True]


def integer(raw: Any) -> int:
    value = float(raw)
    if not value.is_integer() or abs(value) > 1_000_000_000:
        raise ValueError("invalid exchange integer")
    return int(value)


def number(raw: Any, minimum: float = 0) -> float:
    value = float(raw)
    if not math.isfinite(value) or value < minimum:
        raise ValueError("invalid exchange number")
    return value


@dataclass
class ConnectedBook:
    book: PaperBook
    sizes: dict[Symbol, int]
    products: dict[Symbol, dict[str, Any]]
    quotes: dict[Symbol, dict[str, float]]
    active: list[dict[str, Any]]


def read_connected(delta: DeltaDemo, *, require_fresh: bool = True) -> ConnectedBook:
    """Read current signed positions and testnet quotes without paper fallbacks."""
    summary = delta.call("GET", "/v2/positions/margined")
    if not isinstance(summary, list):
        raise DeskError(502, "delta_demo_invalid_positions")
    contracts: dict[str, Contract] = {}
    spots: dict[str, float] = {}
    products: dict[Symbol, dict[str, Any]] = {}
    quotes: dict[Symbol, dict[str, float]] = {}
    sizes: dict[Symbol, int] = {}
    positions: list[Position] = []
    now = datetime.now(UTC)
    try:
        for symbol in SYMBOLS:
            raw = delta.call("GET", f"/v2/products/{symbol}", authenticated=False)
            contract = contract_from_payload(raw, symbol)
            ticker = delta.call("GET", f"/v2/tickers/{symbol}", authenticated=False)
            timestamp = number(ticker["timestamp"])
            if timestamp >= 1e14:
                timestamp /= 1e6
            elif timestamp >= 1e11:
                timestamp /= 1e3
            if (
                ticker["symbol"] != symbol
                or integer(ticker["product_id"]) != contract.product_id
                or (require_fresh and not -2 <= now.timestamp() - timestamp <= MAX_MARK_AGE_SECONDS)
            ):
                raise DeskError(409, "delta_demo_stale_or_mismatched_quote")
            mark = number(ticker["mark_price"], 1e-12)
            bid = ticker.get("quotes", {}).get("best_bid")
            ask = ticker.get("quotes", {}).get("best_ask")
            position = delta.call(
                "GET", "/v2/positions", params={"product_id": str(contract.product_id)}
            )
            size = integer(position["size"])
            contracts[symbol] = contract
            spots[contract.underlying] = mark
            products[symbol] = {
                **asdict(contract),
                "position_size_limit": integer(raw["position_size_limit"]),
                "taker_fee": number(raw["taker_commission_rate"]),
                "operational": raw.get("state") == "live"
                and raw.get("trading_status") == "operational",
                "reduce_only": bool(
                    raw.get("product_specs", {}).get("only_reduce_only_orders_allowed")
                ),
            }
            quotes[symbol] = {"mark": mark, "timestamp": timestamp}
            if bid is not None and ask is not None:
                quotes[symbol].update(bid=number(bid, 1e-12), ask=number(ask, 1e-12))
            sizes[symbol] = size
            if size:
                positions.append(
                    Position(
                        strategy_id=f"DELTA-{symbol}",
                        size=size,
                        instrument=instrument(contract),
                        avg_price=number(position["entry_price"], 1e-12),
                    )
                )
        if any(
            integer(p["size"])
            and integer(p["product_id"]) not in {c.product_id for c in contracts.values()}
            for p in summary
        ):
            raise DeskError(409, "delta_demo_unsupported_portfolio")
        active = delta.call(
            "GET", "/v2/orders", params={"states": "open,pending", "page_size": "1"}
        )
        if not isinstance(active, list):
            raise ValueError("invalid active orders")
    except (KeyError, AttributeError, TypeError, ValueError, HistoryError) as exc:
        raise DeskError(502, "delta_demo_invalid_market_data") from exc
    if require_fresh and any(
        not -2 <= datetime.now(UTC).timestamp() - q["timestamp"] <= MAX_MARK_AGE_SECONDS
        for q in quotes.values()
    ):
        raise DeskError(409, "delta_demo_stale_or_mismatched_quote")
    revision = hashlib.sha256(
        dump([sizes, products, [p.avg_price for p in positions]]).encode()
    ).hexdigest()
    market = MarketState(
        ts=datetime.fromtimestamp(min(q["timestamp"] for q in quotes.values()), UTC),
        spot=spots,
        atm_iv=dict.fromkeys(spots, 0.0),
        rate=0,
    )
    return ConnectedBook(
        PaperBook(
            None,
            {"initial_capital": delta.settings.delta_demo_max_loss * 20},
            contracts,
            positions,
            market,
            revision,
            0,
            None,
        ),
        sizes,
        products,
        quotes,
        active,
    )


def quote_order(
    delta: DeltaDemo,
    connected: ConnectedBook,
    intent: Intent,
    halted: bool,
    *,
    approved_price: str | None = None,
) -> tuple[dict[str, Any], str]:
    if connected.active:
        raise DeskError(409, "delta_demo_open_orders")
    product = connected.products[intent.symbol]
    if not product["operational"] or (product["reduce_only"] and not intent.reduce_only):
        raise DeskError(409, "delta_demo_product_restricted")
    entry = connected.quotes[intent.symbol]
    try:
        ask, bid = entry["ask"], entry["bid"]
        if ask < bid:
            raise ValueError("crossed market")
        touch = ask if intent.side == "buy" else bid
        tick = Decimal(str(product["tick"]))
        rounding = ROUND_UP if intent.side == "buy" else ROUND_DOWN
        touch_price = Decimal(str(touch))
        cushion = Decimal("0.0025") if intent.immediate_or_cancel else Decimal(0)
        factor = 1 + cushion if intent.side == "buy" else 1 - cushion
        limit = ((touch_price * factor) / tick).to_integral_value(rounding=rounding) * tick
        if approved_price is not None:
            limit = Decimal(approved_price)
            if abs(float(limit) / entry["mark"] - 1) > 0.02:
                raise DeskError(409, "delta_demo_price_moved")
        if intent.immediate_or_cancel and (
            (intent.side == "buy" and limit < touch_price)
            or (intent.side == "sell" and limit > touch_price)
        ):
            raise DeskError(409, "delta_demo_limit_no_longer_marketable")
        if limit <= 0 or abs(float(limit) / entry["mark"] - 1) > 0.02:
            raise ValueError("limit outside mark band")
    except (KeyError, ValueError) as exc:
        raise DeskError(409, "delta_demo_no_executable_quote") from exc
    inputs = DecisionInput(
        symbol=intent.symbol,
        contracts=intent.contracts,
        existing_contracts=0,
        loss_limit=min(intent.loss_limit, delta.settings.delta_demo_max_loss),
        concentration_limit=min(
            intent.concentration_limit, delta.settings.delta_demo_concentration_pct
        ),
        shock=-10,
    )
    decision = evaluate(
        connected.book,
        inputs,
        halted,
        side=intent.side,
        limit_price=float(limit),
        fee_rate=product["taker_fee"],
        connected=True,
        reduce_only=intent.reduce_only,
        quantity_limit=min(product["position_size_limit"], delta.settings.delta_demo_max_contracts),
        order_quantity_limit=delta.settings.delta_demo_max_contracts,
    )
    return decision, format(limit, "f")


class DemoJournal:
    """A separate SQLite journal reserves a client ID before any exchange mutation."""

    def __init__(self, path: Path, key_scope: str) -> None:
        self.path = path
        self.key_scope = key_scope

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS delta_orders (
              id TEXT PRIMARY KEY, scope TEXT NOT NULL, phase TEXT NOT NULL, body TEXT NOT NULL
            )""")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def get(self, db: sqlite3.Connection, order_id: str) -> dict[str, Any]:
        row = db.execute(
            "SELECT body FROM delta_orders WHERE id=? AND scope=?", (order_id, self.key_scope)
        ).fetchone()
        if not row:
            raise DeskError(404, "delta_demo_order_unknown")
        result: dict[str, Any] = json.loads(row[0])
        return result

    def save(self, db: sqlite3.Connection, order: dict[str, Any]) -> None:
        db.execute(
            """INSERT INTO delta_orders VALUES (?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET phase=excluded.phase, body=excluded.body
               WHERE delta_orders.scope=excluded.scope""",
            (order["id"], self.key_scope, order["phase"], dump(order)),
        )

    def reserve(self, db: sqlite3.Connection, order: dict[str, Any]) -> None:
        now = datetime.now(UTC).timestamp()
        recent = db.execute(
            """SELECT count(*) FROM delta_orders WHERE scope=?
               AND json_extract(body, '$.reserved_at') > ?""",
            (self.key_scope, now - 60),
        ).fetchone()[0]
        if recent >= 3:
            raise DeskError(429, "delta_demo_order_rate_limit")
        if db.execute(
            "SELECT 1 FROM delta_orders WHERE scope=? "
            "AND phase IN ('reserved','unconfirmed','working')",
            (self.key_scope,),
        ).fetchone():
            raise DeskError(409, "delta_demo_reconciliation_required")
        signal_time = order["signal_time"]
        if (
            signal_time is not None
            and db.execute(
                """SELECT 1 FROM delta_orders WHERE scope=? AND phase NOT IN ('quoted','rejected')
               AND json_extract(body, '$.signal_time')=?
               AND json_extract(body, '$.intent.strategy_id')=?
               AND json_extract(body, '$.intent.side')=?""",
                (
                    self.key_scope,
                    signal_time,
                    order["intent"]["strategy_id"],
                    order["intent"]["side"],
                ),
            ).fetchone()
        ):
            raise DeskError(409, "delta_demo_signal_already_submitted")
        order["phase"] = "reserved"
        order["reserved_at"] = now
        self.save(db, order)


def apply_exchange(order: dict[str, Any], result: Any) -> None:
    """Record exchange order state and cumulative fills. Never infer a fill from submission."""
    try:
        if (
            result["client_order_id"] != order["id"]
            or integer(result["product_id"]) != order["product_id"]
            or integer(result["size"]) != order["quantity"]
            or result["side"] != order["intent"]["side"]
        ):
            raise ValueError("unexpected order identity")
        filled = order["quantity"] - integer(result["unfilled_size"])
        if not 0 <= filled <= order["quantity"]:
            raise ValueError("invalid fill quantity")
        state = result["state"]
        if state not in TERMINAL | {"pending", "open"}:
            raise ValueError("unknown order state")
        if state == "closed" and filled != order["quantity"]:
            raise ValueError("inconsistent closed order")
        if filled < order.get("filled_contracts", 0):
            raise ValueError("exchange fill quantity went backwards")
        exchange_id = int(str(result["id"]))
        if not 0 < exchange_id <= 2**63 - 1:
            raise ValueError("invalid exchange order ID")
        order.update(
            exchange_id=exchange_id,
            exchange_state=state,
            filled_contracts=filled,
            phase="working",
        )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise DeskError(502, "delta_demo_invalid_order") from exc


def reconcile_order(delta: DeltaDemo, order: dict[str, Any]) -> None:
    raw = delta.call("GET", f"/v2/orders/client_order_id/{order['id']}")
    apply_exchange(order, raw)
    fills = delta.call(
        "GET", "/v2/fills", params={"product_ids": str(order["product_id"]), "page_size": "100"}
    )
    if not isinstance(fills, list):
        raise DeskError(502, "delta_demo_invalid_fills")
    order["fills"] = [
        {k: f[k] for k in ("id", "size", "price", "created_at") if k in f}
        for f in fills
        if isinstance(f, dict) and str(f.get("order_id")) == str(order["exchange_id"])
    ]
    connected = read_connected(delta)
    symbol = order["intent"]["symbol"]
    signed_fills = order["filled_contracts"] * (1 if order["intent"]["side"] == "buy" else -1)
    order["position_verified"] = connected.sizes[symbol] == order["initial_position"] + signed_fills
    order.pop("reconciled_risk", None)
    if order["position_verified"]:
        risk = assess(connected.book, connected.book.positions)
        directional = {
            instrument_symbol: position
            * connected.products[instrument_symbol]["multiplier"]
            * connected.quotes[instrument_symbol]["mark"]
            for instrument_symbol, position in connected.sizes.items()
        }
        order["reconciled_risk"] = {
            "directional_exposure": directional,
            "gross_exposure": sum(abs(value) for value in directional.values()),
            "net_exposure": sum(directional.values()),
            "es95": risk.report.es95,
            "position_contracts": connected.sizes[symbol],
            "market_as_of": connected.book.market.ts.isoformat() if connected.book.market else None,
        }
        if order["exchange_state"] in TERMINAL:
            order["phase"] = "reconciled"


def review(
    delta: DeltaDemo,
    journal: DemoJournal,
    intent: Intent,
    halted: bool,
    *,
    paper: PaperDesk | None = None,
) -> dict[str, Any]:
    connected = read_connected(delta)
    signal_time = None
    if intent.strategy_id:
        if paper is None:
            raise DeskError(409, "delta_demo_signal_source_unavailable")
        signal_time = verify_strategy_signal(delta, paper, intent, connected.sizes[intent.symbol])
    decision, limit = quote_order(delta, connected, intent, halted)
    quoted_at = datetime.now(UTC).timestamp()
    order = {
        "id": uuid4().hex,
        "phase": "quoted",
        "quoted_at": quoted_at,
        "expires_at": quoted_at
        + (IOC_QUOTE_SECONDS if intent.immediate_or_cancel else QUOTE_SECONDS),
        "intent": intent.model_dump(),
        "signal_time": signal_time,
        "snapshot": connected.book.revision,
        "product_id": connected.products[intent.symbol]["product_id"],
        "quantity": decision["eligible_contracts"],
        "limit_price": limit,
        "decision": decision,
        "initial_position": connected.sizes[intent.symbol],
    }
    with journal.write() as db:
        journal.save(db, order)
    return order


def approve(
    delta: DeltaDemo,
    journal: DemoJournal,
    order_id: str,
    request: Request,
) -> dict[str, Any]:
    if not delta.settings.delta_demo_orders:
        raise DeskError(403, "delta_demo_orders_disabled")
    with journal.write() as db:
        order = journal.get(db, order_id)
    if order["phase"] != "quoted":
        return order
    expires_at = order.get("expires_at", order["quoted_at"] + QUOTE_SECONDS)
    if not order["quantity"] or datetime.now(UTC).timestamp() >= expires_at:
        raise DeskError(409, "delta_demo_quote_ineligible")
    intent = Intent.model_validate(order["intent"])
    if order["signal_time"] is not None:
        current_candle = int(datetime.now(UTC).timestamp()) // 300 * 300
        if order["signal_time"] != current_candle:
            raise DeskError(409, "delta_demo_signal_expired")
    connected = read_connected(delta)
    if connected.book.revision != order["snapshot"]:
        raise DeskError(409, "delta_demo_portfolio_changed")
    desk = request.app.state.desk
    with desk.lock:
        decision, _ = quote_order(
            delta,
            connected,
            intent,
            bool(desk.settings["kill_switch"]),
            approved_price=order["limit_price"],
        )
        if decision["eligible_contracts"] != order["quantity"]:
            raise DeskError(409, "delta_demo_decision_changed")
        if datetime.now(UTC).timestamp() >= expires_at:
            raise DeskError(409, "delta_demo_quote_ineligible")
        with journal.write() as db:
            current = journal.get(db, order_id)
            if current["phase"] != "quoted":
                return current
            journal.reserve(db, order)
        try:
            acknowledgement = delta.call(
                "POST",
                "/v2/orders",
                body={
                    "product_id": order["product_id"],
                    "size": order["quantity"],
                    "side": intent.side,
                    "order_type": "limit_order",
                    "time_in_force": "ioc" if intent.immediate_or_cancel else "gtc",
                    "limit_price": order["limit_price"],
                    "reduce_only": intent.reduce_only,
                    "client_order_id": order_id,
                },
            )
        except DeskError as exc:
            order["phase"] = (
                "rejected" if exc.code == "delta_demo_exchange_rejected" else "unconfirmed"
            )
            order["submission_error"] = exc.code
        else:
            # Store only validated exchange state. Reconciliation is a separate read.
            try:
                apply_exchange(order, acknowledgement)
            except DeskError:
                order["phase"] = "unconfirmed"
        with journal.write() as db:
            journal.save(db, order)
    return order


def verify_strategy_signal(
    delta: DeltaDemo, paper: PaperDesk, intent: Intent, current_size: int
) -> int:
    """Evaluate a fresh, finalized testnet candle using a built-in or saved immutable rule."""
    assert intent.strategy_id is not None
    with paper.store.open() as db:
        rule, _ = saved_rule(db, intent.strategy_id, intent.strategy_version, {})
    if rule.spec.instrument != intent.symbol or (intent.side == "sell" and not intent.reduce_only):
        raise DeskError(422, "delta_demo_signal_instrument")
    if (intent.side == "buy" and current_size != 0) or (
        intent.side == "sell" and current_size <= 0
    ):
        raise DeskError(409, "delta_demo_signal_position_conflict")
    end = int(datetime.now(UTC).timestamp()) // 300 * 300
    start = end - (rule.spec.warmup_bars + 2) * 300
    rows = delta.call(
        "GET",
        "/v2/history/candles",
        authenticated=False,
        params={
            "symbol": intent.symbol,
            "resolution": "5m",
            "start": str(start),
            "end": str(end),
        },
    )
    try:
        closes = {integer_time(r["time"]): number(r["close"], 1e-12) for r in rows}
        if not all(ts in closes for ts in range(start, end, 300)):
            raise ValueError("missing finalized candles")
    except (KeyError, ValueError, TypeError) as exc:
        raise DeskError(409, "delta_demo_signal_history_missing") from exc
    for ts in range(start, end - 300, 300):
        rule.evaluate(closes[ts], current_size > 0)
    if rule.evaluate(closes[end - 300], current_size > 0) != intent.side:
        raise DeskError(409, "delta_demo_no_current_signal")
    return end


def integer_time(raw: Any) -> int:
    ts = int(raw)
    if float(raw) != ts or ts % 300:
        raise ValueError("unaligned five-minute candle")
    return ts


def connected_order_router(settings: Settings, paper: PaperDesk) -> APIRouter:
    def access(response: Response, authorization: Annotated[str | None, Header()] = None) -> None:
        authorize_demo(settings, authorization)
        response.headers["Cache-Control"] = "no-store"

    routes = APIRouter(prefix="/delta-demo", dependencies=[Depends(access)])

    def journal() -> DemoJournal:
        if settings.delta_api_key is None:
            raise DeskError(503, "delta_demo_unconfigured")
        scope = hashlib.sha256(settings.delta_api_key.get_secret_value().encode()).hexdigest()
        return DemoJournal(settings.db_path.with_name("connected-demo.db"), scope)

    @routes.get("/account")
    def account() -> dict[str, Any]:
        with httpx.Client(timeout=4, trust_env=False, follow_redirects=False) as client:
            delta = DeltaDemo(settings, client)
            snapshot = read_connected(delta, require_fresh=False)
            balances = delta.call("GET", "/v2/wallet/balances")
            if not isinstance(balances, list):
                raise DeskError(502, "delta_demo_invalid_balances")
            return {
                "environment": "delta-india-testnet",
                "orders_enabled": settings.delta_demo_orders,
                "positions": snapshot.sizes,
                "marketplace_strategies": strategy_ids(),
                "products": snapshot.products,
                "quotes": snapshot.quotes,
                "verified_at": datetime.now(UTC).isoformat(),
                "balances": [
                    {
                        k: row[k]
                        for k in ("asset_symbol", "balance", "available_balance")
                        if k in row
                    }
                    for row in balances
                    if isinstance(row, dict)
                ],
            }

    @routes.post("/orders/review")
    def review_order(intent: Intent, request: Request) -> dict[str, Any]:
        with httpx.Client(timeout=4, trust_env=False, follow_redirects=False) as client:
            delta = DeltaDemo(settings, client)
            return review(
                delta,
                journal(),
                intent,
                bool(request.app.state.desk.settings["kill_switch"]),
                paper=paper,
            )

    @routes.post("/orders/{order_id}/approve")
    def approve_order(order_id: str, _approval: Approval, request: Request) -> dict[str, Any]:
        with httpx.Client(timeout=4, trust_env=False, follow_redirects=False) as client:
            return approve(DeltaDemo(settings, client), journal(), order_id, request)

    @routes.get("/orders")
    def orders() -> list[dict[str, Any]]:
        store = journal()
        with store.write() as db:
            return [
                json.loads(row[0])
                for row in db.execute(
                    "SELECT body FROM delta_orders WHERE scope=? ORDER BY rowid DESC LIMIT 30",
                    (store.key_scope,),
                )
            ]

    def refresh(order_id: str, *, cancel: bool = False) -> dict[str, Any]:
        store = journal()
        with (
            store.write() as db,
            httpx.Client(timeout=4, trust_env=False, follow_redirects=False) as client,
        ):
            order = store.get(db, order_id)
            if order["phase"] == "reserved":
                if datetime.now(UTC).timestamp() - order["reserved_at"] < 30:
                    return order
                order["phase"] = "unconfirmed"
            if order["phase"] not in ("unconfirmed", "working"):
                return order
            delta = DeltaDemo(settings, client)
            if cancel:
                acknowledgement = delta.call(
                    "DELETE",
                    "/v2/orders",
                    body={
                        "client_order_id": order_id,
                        "product_id": order["product_id"],
                    },
                )
                apply_exchange(order, acknowledgement)
            order["position_verified"] = False
            order.pop("reconciled_risk", None)
            try:
                reconcile_order(delta, order)
            except DeskError as exc:
                order["reconciliation_error"] = exc.code
            else:
                order.pop("reconciliation_error", None)
            store.save(db, order)
            return order

    @routes.post("/orders/{order_id}/reconcile")
    def reconcile(order_id: str) -> dict[str, Any]:
        return refresh(order_id)

    @routes.post("/orders/{order_id}/cancel")
    def cancel_order(order_id: str, _approval: Approval) -> dict[str, Any]:
        return refresh(order_id, cancel=True)

    return routes
