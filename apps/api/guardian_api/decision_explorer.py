"""Isolated pre-trade risk experiments over a snapshot of the paper book."""

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import Field

from guardian_api.backtest import ExecutionConfig, fill_price
from guardian_api.contracts import RequestModel
from guardian_api.desk import DeskError
from guardian_api.historical_paper import PaperDesk
from guardian_api.unified_paper import PaperBook, assess, instrument, read_book
from guardian_risk.models import Position


class DecisionInput(RequestModel):
    symbol: Literal["BTCUSD", "ETHUSD"]
    contracts: int = Field(ge=1, le=1_000_000, strict=True)
    existing_contracts: int = Field(ge=-1_000_000, le=1_000_000, strict=True)
    loss_limit: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)
    concentration_limit: float = Field(gt=0, le=100, allow_inf_nan=False)
    shock: float = Field(ge=-99, le=100, allow_inf_nan=False)


def evaluate(
    book: PaperBook,
    intent: DecisionInput,
    halted: bool,
    *,
    side: Literal["buy", "sell"] = "buy",
    limit_price: float | None = None,
    fee_rate: float | None = None,
    connected: bool = False,
    reduce_only: bool = False,
    quantity_limit: int | None = None,
    order_quantity_limit: int | None = None,
) -> dict[str, Any]:
    market = book.market
    if market is None or book.unavailable or intent.symbol not in book.contracts:
        raise DeskError(409, book.unavailable or "paper_market_waiting")
    contract = book.contracts[intent.symbol]
    mark = market.spot[contract.underlying]
    position = Position(
        strategy_id="SANDBOX",
        instrument=instrument(contract),
        size=intent.existing_contracts,
        avg_price=mark,
    )
    positions = [*book.positions, position] if intent.existing_contracts else book.positions
    base = assess(book, positions)
    settings = ExecutionConfig()
    price = (
        limit_price
        if limit_price is not None
        else fill_price(mark, contract.tick, side, settings.slippage_bps)
    )
    rate = fee_rate if fee_rate is not None else settings.fee_bps / 10_000
    direction_sign = 1 if side == "buy" else -1
    original = sum(p.size for p in positions if p.instrument.symbol == intent.symbol)
    unchanged = [p for p in positions if p.instrument.symbol != intent.symbol]
    overlap = sum(
        abs(p.size) * contract.multiplier * mark
        for p in positions
        if p.instrument.symbol == intent.symbol and p.size * direction_sign > 0
    )

    def metrics(quantity: int) -> dict[str, float]:
        candidate = position.model_copy(update={"strategy_id": "PROPOSED", "size": quantity})
        combined = [*positions, candidate] if quantity else positions
        if connected and quantity:
            net_size = original + direction_sign * quantity
            combined = (
                [*unchanged, candidate.model_copy(update={"size": net_size})]
                if net_size
                else unchanged
            )
        risk = assess(book, combined, base.context.scenarios) if quantity else base
        notionals = [
            (
                p.instrument.symbol,
                p.size * p.instrument.multiplier * market.spot[p.instrument.underlying],
            )
            for p in combined
        ]
        gross = sum(abs(value) for _, value in notionals)
        net = sum(value for _, value in notionals)
        asset_exposures: dict[str, float] = {}
        for symbol, value in notionals:
            asset_exposures[symbol] = asset_exposures.get(symbol, 0.0) + abs(value)
        fees = quantity * contract.multiplier * price * rate
        cost = fees + quantity * contract.multiplier * max(0, direction_sign * (price - mark))
        return {
            "es95": risk.report.es95,
            "gross_exposure": gross,
            "net_exposure": net,
            "same_direction_exposure": overlap,
            "max_asset_concentration": max(asset_exposures.values(), default=0.0) / gross * 100
            if gross
            else 0,
            "shock_pnl": net * intent.shock / 100 - cost,
            "estimated_cost": cost,
        }

    def violations(result: dict[str, float], quantity: int) -> list[str]:
        reasons = []
        if result["es95"] + result["estimated_cost"] > intent.loss_limit:
            reasons.append("tail_loss_limit")
        if result["max_asset_concentration"] > intent.concentration_limit:
            reasons.append("asset_concentration_limit")
        if (
            quantity_limit is not None
            and abs(original + direction_sign * quantity) > quantity_limit
        ):
            reasons.append("position_size_limit")
        if order_quantity_limit is not None and quantity > order_quantity_limit:
            reasons.append("order_size_limit")
        if reduce_only and (original * direction_sign >= 0 or quantity > abs(original)):
            reasons.append("reduce_only_quantity")
        return reasons

    requested = metrics(intent.contracts)
    before = metrics(0)
    reasons = violations(requested, intent.contracts)
    eligible = 0
    projected = before
    if halted:
        reasons = ["kill_switch"]
    elif intent.contracts % contract.lot:
        reasons = ["invalid_lot"]
    elif not base.report.coverage_valid:
        reasons = ["insufficient_stress_coverage"]
    elif not reasons:
        eligible, projected = intent.contracts, requested
    else:
        for numerator in (3, 2, 1):
            quantity = intent.contracts * numerator // (4 * contract.lot) * contract.lot
            if quantity and not violations(candidate := metrics(quantity), quantity):
                eligible, projected = quantity, candidate
                break
    decision = "ALLOW" if eligible == intent.contracts else "RESIZE" if eligible else "BLOCK"
    explanations = {
        "tail_loss_limit": "Estimated tail loss plus order costs exceeds the permitted loss.",
        "asset_concentration_limit": "An asset exceeds the portfolio concentration limit.",
        "kill_switch": "The kill switch blocks order submission.",
        "position_size_limit": "The projected position exceeds the position size limit.",
        "order_size_limit": "The order exceeds the connected demo size limit.",
        "reduce_only_quantity": "The order must reduce the current position without reversing it.",
        "invalid_lot": "The requested quantity does not match the contract lot size.",
        "insufficient_stress_coverage": "Insufficient stress coverage for this decision.",
    }
    return {
        "simulated": True,
        "snapshot_id": book.revision,
        "market_as_of": market.ts.isoformat(),
        "decision": decision,
        "requested_contracts": intent.contracts,
        "eligible_contracts": eligible,
        "reason_codes": reasons or ["within_limits"],
        "explanation": " ".join(explanations[reason] for reason in reasons)
        or "The requested quantity meets both limits.",
        "constraints": {
            "lot": contract.lot,
            "loss_limit": intent.loss_limit,
            "concentration_limit": intent.concentration_limit,
        },
        "before": before,
        "requested": requested,
        "projected": projected,
    }


def decision_explorer_router(paper: PaperDesk) -> APIRouter:
    routes = APIRouter(prefix="/decision-explorer", tags=["Decision Explorer"])

    @routes.post("")
    def explore(intent: DecisionInput, request: Request) -> dict[str, Any]:
        with paper.store.open() as db:
            book = read_book(db, int(datetime.now(UTC).timestamp()))
        return evaluate(book, intent, bool(request.app.state.desk.settings["kill_switch"]))

    return routes
