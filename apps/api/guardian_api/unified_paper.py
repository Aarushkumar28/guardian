"""Portfolio advisory and manual fills over the observed paper account."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from pydantic import Field

from guardian_api.backtest import Account, ExecutionConfig, fill_price
from guardian_api.contracts import RequestModel
from guardian_api.desk import Desk, DeskError, identifier
from guardian_api.historical_paper import PaperDesk, account_view, current_session
from guardian_api.historical_shocks import dated_shocks
from guardian_api.market_data import Contract
from guardian_api.paper_storage import ACCOUNT_ID, LIVE_MODE, STEP, dump
from guardian_api.strategy_registry import resolve, strategy_ids
from guardian_api.subscription_fit import subscription_fit
from guardian_risk.context import DEFAULT_HORIZON_DAYS, DEFAULT_K, synthetic_history
from guardian_risk.ledger import MANUAL_STRATEGY_ID, exposure_vectors
from guardian_risk.models import Instrument, InstrumentKind, MarketState, Position
from guardian_risk.portfolio_overlap import exposure_pairs, stress_rows
from guardian_risk.scenarios import ScenarioSet, build_scenarios
from guardian_risk.snapshot import RiskSnapshot, snapshot

SEED = 42
BUDGET_FRACTION = 0.05


class ManualIntent(RequestModel):
    symbol: Literal["BTCUSD", "ETHUSD"]
    side: Literal["buy", "sell"]
    contracts: int = Field(ge=1, le=1_000_000_000, strict=True)


class ManualOrder(ManualIntent):
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9_-]{8,80}$")
    confirm_override: bool = False


@dataclass(frozen=True)
class PaperBook:
    session: sqlite3.Row | None
    account: dict[str, Any]
    contracts: dict[str, Contract]
    positions: list[Position]
    market: MarketState | None
    revision: str
    fill_count: int
    unavailable: str | None
    drawdown: float | None = None

    @property
    def budget(self) -> float:
        return float(self.account["initial_capital"]) * BUDGET_FRACTION


def instrument(contract: Contract) -> Instrument:
    return Instrument(
        symbol=contract.symbol,
        underlying=contract.underlying,
        multiplier=contract.multiplier,
        kind=InstrumentKind.PERP,
    )


def read_book(db: sqlite3.Connection, now: int) -> PaperBook:
    session = current_session(db)
    account = account_view(db)
    revisions = db.execute(
        "SELECT (SELECT MAX(rowid) FROM paper_fills), (SELECT MAX(rowid) FROM paper_manual_fills)"
    ).fetchone()
    fill_count = sum(value or 0 for value in revisions)
    revision = identifier(
        "paper-portfolio",
        session["id"] if session else None,
        session["cursor"] if session else None,
        *revisions,
        account["unallocated"],
    )
    contracts: dict[str, Contract] = {}
    positions: list[Position] = []
    market = None
    unavailable: str | None = (
        "paper_session_required" if session is None else "paper_market_waiting"
    )
    if session is not None and session["market"]:
        contracts = {
            symbol: Contract(**value) for symbol, value in json.loads(session["contracts"]).items()
        }
        marks = json.loads(session["market"])
        spot = {
            contract.underlying: marks[symbol]["close"] for symbol, contract in contracts.items()
        }
        market = MarketState(
            ts=datetime.fromtimestamp(session["cursor"], UTC),
            spot=spot,
            atm_iv=dict.fromkeys(spot, 0.0),
            rate=0.0,
        )
        positions = [
            Position(
                strategy_id=item["strategy_instance_id"]
                if item["strategy_id"] != MANUAL_STRATEGY_ID
                else MANUAL_STRATEGY_ID,
                instrument=instrument(contracts[item["instrument"]]),
                size=item["contracts"],
                avg_price=item["entry_price"],
            )
            for item in account["positions"]
        ]
        unavailable = None
        if session["execution_mode"] == LIVE_MODE:
            feed = db.execute(
                "SELECT state FROM paper_live_feed WHERE session_id=?", (session["id"],)
            ).fetchone()
            if (
                not feed
                or feed["state"] != "connected"
                or not 0 <= now - session["cursor"] <= 2 * STEP
            ):
                unavailable = "paper_quote_stale"
    drawdown = None
    if session is not None and market is not None:
        historical_peak = db.execute(
            "SELECT MAX(json_extract(body,'$.equity')) FROM paper_account_marks WHERE session_id=?",
            (session["id"],),
        ).fetchone()[0]
        peak = max(account["initial_capital"], account["equity"], historical_peak or 0)
        drawdown = (peak - account["equity"]) / peak
    return PaperBook(
        session, account, contracts, positions, market, revision, fill_count, unavailable, drawdown
    )


def assess(
    book: PaperBook, positions: list[Position], scenarios: ScenarioSet | None = None
) -> RiskSnapshot:
    market = book.market
    assert market is not None
    if scenarios is None:
        history, regimes = synthetic_history(SEED, market)
        scenarios = build_scenarios(history, DEFAULT_K, SEED, DEFAULT_HORIZON_DAYS, regimes)
    # The frozen snapshot needs at least one attribution column to allocate a budget.
    flat = Position(
        strategy_id=MANUAL_STRATEGY_ID,
        instrument=instrument(book.contracts["BTCUSD"]),
        size=0,
        avg_price=0,
    )
    return snapshot(
        positions or [flat], market, SEED, scenarios=scenarios, total_budget=book.budget
    )


def risk_view(book: PaperBook) -> dict[str, Any]:
    result = assess(book, book.positions) if book.market is not None else None
    return {
        "simulated": True,
        "snapshot_id": book.revision,
        "fill_count": book.fill_count,
        "account": book.account,
        "session_id": book.session["id"] if book.session else None,
        "market_as_of": book.session["cursor"] if book.market and book.session else None,
        "execution_mode": book.session["execution_mode"] if book.session else None,
        "drawdown": book.drawdown,
        "quotes": {symbol: book.market.spot[c.underlying] for symbol, c in book.contracts.items()}
        if book.market
        else {},
        "quote_status": book.unavailable,
        "budget": book.budget,
        "report": result.report.model_dump(mode="json") if result else None,
        "ladder_level": result.ladder.level.value if result else None,
        "n_scenarios": result.n_scenarios if result else 0,
        "horizon_days": DEFAULT_HORIZON_DAYS,
        "scenario_source": "seeded_simulated_history_and_stress_grid",
        "exposures": [asdict(row) for row in exposure_vectors(book.positions, book.market)]
        if book.market
        else [],
        "overlap": [asdict(row) for row in exposure_pairs(book.positions, book.market)]
        if book.market
        else [],
    }


@dataclass(frozen=True)
class ManualChange:
    contracts: int
    entry_price: float
    reserved: float
    realized: float
    fee: float
    slippage: float
    fill_price: float
    cash_after: float


def project_manual(db: sqlite3.Connection, book: PaperBook, order: ManualIntent) -> ManualChange:
    assert book.market is not None
    contract = book.contracts[order.symbol]
    if order.contracts % contract.lot:
        raise DeskError(422, "below_lot_step")
    row = db.execute(
        "SELECT * FROM paper_manual_positions WHERE symbol=?", (order.symbol,)
    ).fetchone()
    old_size, old_price, old_reserve = (
        (row["contracts"], row["entry_price"], row["reserved"]) if row else (0, 0.0, 0.0)
    )
    buying = order.side == "buy"
    size = old_size + (order.contracts if buying else -order.contracts)
    if size < 0:
        raise DeskError(409, "paper_sell_exceeds_position")
    config = ExecutionConfig()
    mark = book.market.spot[contract.underlying]
    price = fill_price(mark, contract.tick, order.side, config.slippage_bps)
    if price <= 0:
        raise DeskError(409, "no_mark")
    units = order.contracts * contract.multiplier
    fee = units * price * config.fee_bps / 10_000
    entry_price = (old_size * old_price + order.contracts * price) / size if buying else old_price
    reserved = size * contract.multiplier * entry_price
    realized = 0.0 if buying else units * (price - old_price)
    cash = book.account["unallocated"] + old_reserve - reserved + realized - fee
    if cash < -1e-9:
        raise DeskError(409, "insufficient_paper_capital")
    return ManualChange(
        size, entry_price, reserved, realized, fee, units * abs(price - mark), price, max(cash, 0.0)
    )


def preview_order(
    db: sqlite3.Connection,
    book: PaperBook,
    order: ManualIntent,
    pct_min_base: float,
) -> tuple[dict[str, Any], ManualChange]:
    if book.unavailable:
        raise DeskError(409, book.unavailable)
    change = project_manual(db, book, order)
    base = assess(book, book.positions)
    projected = [
        p
        for p in book.positions
        if not (p.strategy_id == MANUAL_STRATEGY_ID and p.instrument.symbol == order.symbol)
    ]
    if change.contracts:
        projected.append(
            Position(
                strategy_id=MANUAL_STRATEGY_ID,
                instrument=instrument(book.contracts[order.symbol]),
                size=change.contracts,
                avg_price=change.entry_price,
            )
        )
    after = assess(book, projected, base.context.scenarios)
    delta = after.report.es95 - base.report.es95
    if not after.report.coverage_valid:
        raise DeskError(409, "insufficient_stress_coverage")
    if after.report.confidence == "low" and delta > 0:
        raise DeskError(409, "low_confidence")
    return {
        "simulated": True,
        "snapshot_id": book.revision,
        "es_before": base.report.es95,
        "es_after": after.report.es95,
        "delta_usd": delta,
        "delta_pct": delta / base.report.es95
        if base.report.es95 > 0 and base.report.es95 >= pct_min_base
        else None,
        "ladder_after": after.ladder.level.value,
        "budget": book.budget,
        "needs_override": after.report.es95 > book.budget and delta > 0,
        "multiplier": book.contracts[order.symbol].multiplier,
        "order_notional": order.contracts
        * book.contracts[order.symbol].multiplier
        * change.fill_price,
        "resulting_contracts": change.contracts,
        "fill_price": change.fill_price,
        "fee": change.fee,
        "stress": [
            asdict(row) for row in stress_rows(book.positions, projected, base.context.market)
        ],
        "contributions": after.report.contributions,
    }, change


def place_order(paper: PaperDesk, desk: Desk, order: ManualOrder) -> tuple[dict[str, Any], bool]:
    payload = order.model_dump()
    with desk.lock, paper.store.open(write=True) as db:
        prior = db.execute(
            "SELECT body FROM paper_manual_fills WHERE request_id=?", (order.idempotency_key,)
        ).fetchone()
        if prior:
            result = json.loads(prior["body"])
            if result["request"] != payload:
                raise DeskError(409, "idempotency_conflict")
            return result, True
        if desk.settings["kill_switch"]:
            raise DeskError(409, "kill_switch")
        now = int(datetime.now(UTC).timestamp())
        book = read_book(db, now)
        if order.snapshot_id != book.revision:
            raise DeskError(409, "snapshot_changed")
        check, change = preview_order(db, book, order, desk.config.pct_min_base)
        if check["needs_override"] and not order.confirm_override:
            raise DeskError(409, "override_confirmation_required")
        assert book.session is not None
        result = {
            "simulated": True,
            "forwarded": False,
            "suggest_only": True,
            "id": identifier("manual-paper", order.idempotency_key),
            "strategy_id": MANUAL_STRATEGY_ID,
            "symbol": order.symbol,
            "side": order.side,
            "contracts": order.contracts,
            "fill_price": change.fill_price,
            "fee": change.fee,
            "recorded_at": now,
            "ts": book.session["cursor"],
            "session_id": book.session["id"],
            "after_trade_es95": check["es_after"],
            "request": payload,
        }
        db.execute(
            "INSERT INTO paper_manual_fills VALUES (?,?,?,?,?,?)",
            (
                order.idempotency_key,
                book.session["id"],
                change.realized,
                change.fee,
                change.slippage,
                dump(result),
            ),
        )
        if change.contracts:
            db.execute(
                """INSERT INTO paper_manual_positions VALUES (?,?,?,?)
                ON CONFLICT(symbol) DO UPDATE SET
                contracts=excluded.contracts,entry_price=excluded.entry_price,reserved=excluded.reserved""",
                (order.symbol, change.contracts, change.entry_price, change.reserved),
            )
        else:
            db.execute("DELETE FROM paper_manual_positions WHERE symbol=?", (order.symbol,))
        db.execute(
            "UPDATE paper_accounts SET unallocated=? WHERE id=?", (change.cash_after, ACCOUNT_ID)
        )
        return result, False


class MarketplaceFitIntent(RequestModel):
    strategy_id: str
    allocated_capital: float = Field(ge=1, le=50_000, allow_inf_nan=False)
    config: dict[str, Any] = Field(default_factory=dict)


def marketplace_fit(
    book: PaperBook, symbol: str, config: ExecutionConfig, base: RiskSnapshot | None
) -> dict[str, Any]:
    """Estimate incremental ES if a fresh instance opens one target-sized long."""
    start = config.initial_capital
    result = {
        "simulated": True,
        "snapshot_id": book.revision,
        "allocated_capital": start,
        "unallocated": book.account["unallocated"],
        "can_reserve": start <= book.account["unallocated"],
        "limit": book.budget,
        "market_as_of": book.session["cursor"] if book.session and book.market else None,
    }
    if book.unavailable or book.market is None or base is None:
        return {**result, "status": book.unavailable or "paper_market_waiting"}
    contract = book.contracts.get(symbol)
    if contract is None:
        return {**result, "status": "market_not_in_session"}
    mark = book.market.spot[contract.underlying]
    price = fill_price(mark, contract.tick, "buy", config.slippage_bps)
    contracts = Account(start).size(
        contract, price, start, config.allocation, config.fee_bps / 10000
    )
    if not contracts:
        return {**result, "status": "below_minimum_lot"}
    candidate = Position(
        strategy_id="marketplace-preview",
        instrument=instrument(contract),
        size=contracts,
        avg_price=price,
    )
    after = assess(book, [*book.positions, candidate], base.context.scenarios)
    if not after.report.coverage_valid:
        return {**result, "status": "insufficient_stress_coverage"}
    return {
        **result,
        "status": "estimated",
        "es_before": base.report.es95,
        "es_after": after.report.es95,
        "delta_usd": after.report.es95 - base.report.es95,
        "contracts": contracts,
        "notional": contracts * contract.multiplier * mark,
        "stress": [
            asdict(row)
            for row in stress_rows(book.positions, [*book.positions, candidate], book.market)
        ],
        "contributions": after.report.contributions,
    }


def unified_paper_router(paper: PaperDesk, fit_budget_pct: float) -> APIRouter:
    routes = APIRouter(prefix="/paper-portfolio", tags=["Unified paper portfolio"])

    @routes.get("/risk")
    def risk() -> dict[str, Any]:
        with paper.store.open() as db:
            return risk_view(read_book(db, int(datetime.now(UTC).timestamp())))

    @routes.get("/historical-shocks")
    def historical_shocks() -> dict[str, Any]:
        return dated_shocks(paper.market)

    def fit_snapshot() -> tuple[PaperBook, RiskSnapshot | None]:
        with paper.store.open() as db:
            book = read_book(db, int(datetime.now(UTC).timestamp()))
        base = assess(book, book.positions) if book.market and not book.unavailable else None
        return book, base

    @routes.get("/subscription-fit/{strategy_id}")
    def recorded_fit(strategy_id: str, version: str | None = None) -> dict[str, Any]:
        with paper.store.open() as db:
            book = read_book(db, int(datetime.now(UTC).timestamp()))
        return subscription_fit(
            paper,
            strategy_id,
            book.budget,
            fit_budget_pct,
            float(book.account["unallocated"]),
            through=book.session["cursor"] if book.session else None,
            version=version,
        )

    @routes.get("/marketplace-fit")
    def marketplace_fit_defaults() -> dict[str, Any]:
        book, base = fit_snapshot()
        items = {}
        for strategy_id in strategy_ids():
            rule, config, _ = resolve(strategy_id)
            items[strategy_id] = marketplace_fit(book, rule.spec.instrument, config, base)
        return {"simulated": True, "items": items}

    @routes.post("/marketplace-fit")
    def marketplace_fit_selected(intent: MarketplaceFitIntent) -> dict[str, Any]:
        rule, config, _ = resolve(
            intent.strategy_id, {**intent.config, "initial_capital": intent.allocated_capital}
        )
        book, base = fit_snapshot()
        return marketplace_fit(book, rule.spec.instrument, config, base)

    @routes.post("/preflight")
    def preflight(intent: ManualIntent, request: Request) -> dict[str, Any]:
        desk: Desk = request.app.state.desk
        with paper.store.open() as db:
            book = read_book(db, int(datetime.now(UTC).timestamp()))
            return preview_order(db, book, intent, desk.config.pct_min_base)[0]

    @routes.get("/orders")
    def orders() -> dict[str, Any]:
        with paper.store.open() as db:
            return {
                "simulated": True,
                "items": [
                    json.loads(row["body"])
                    for row in db.execute(
                        "SELECT body FROM paper_manual_fills ORDER BY rowid DESC LIMIT 50"
                    )
                ],
            }

    @routes.post("/orders")
    def order(body: ManualOrder, request: Request, response: Response) -> dict[str, Any]:
        result, repeated = place_order(paper, request.app.state.desk, body)
        response.headers["Idempotent-Replay"] = str(repeated).lower()
        return result

    return routes
