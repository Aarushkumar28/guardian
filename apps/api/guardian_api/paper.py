"""Separate simulated paper ledger: no replay, controller, or stream writes."""

from typing import Any

from guardian_api.contracts import PaperOrder, Preflight
from guardian_api.desk import Desk, DeskError, identifier
from guardian_api.preflight import preflight
from guardian_risk.models import Instrument, InstrumentKind
from guardian_sim.strategies import mark


def place_paper_order(desk: Desk, body: PaperOrder) -> tuple[dict[str, Any], bool]:
    """Re-evaluate under lock; atomically store one replay-mark fill per key."""
    with desk.lock:
        key = identifier("paper", body.run_id, body.idempotency_key)
        payload = body.model_dump(mode="json")
        previous = desk.store.get("paper_orders", key)
        if previous is not None:
            if previous["request"] != payload:
                raise DeskError(409, "idempotency_conflict")
            return previous, True
        if body.run_id != desk.state["run_id"] or body.tick_index != desk.state["tick_index"]:
            raise DeskError(409, "snapshot_changed")
        decision = preflight(desk, Preflight(symbol=body.symbol, side=body.side, size=body.size))
        if decision["verdict"] == "blocked":
            raise DeskError(409, str(decision["reason_code"]))
        override = decision["verdict"] == "too_big"
        if override and not body.confirm_override:
            raise DeskError(409, "override_confirmation_required")
        tick = desk.catalog.risk_tick(body.tick_index)
        instrument = next(
            (p.instrument for p in tick.book if p.instrument.symbol == body.symbol), None
        )
        if instrument is None:
            instrument = Instrument(
                symbol=body.symbol,
                underlying=body.symbol.removesuffix("-PERP"),
                kind=InstrumentKind.PERP,
            )
        price = mark(instrument, tick.market)
        result = {
            "simulated": True,
            "forwarded": False,
            "id": key,
            "run_id": body.run_id,
            "tick_index": body.tick_index,
            "ts": tick.market.ts.isoformat(),
            "strategy_id": "MANUAL",
            "suggest_only": True,
            "symbol": body.symbol,
            "side": body.side,
            "size": decision["evaluated_size"],
            "requested_size": float(body.size),
            "fill_price": price,
            "status": "simulated_fill",
            "override": override,
            "preflight": decision,
            "request": payload,
            "after_trade": {
                "simulated": True,
                "es95": decision["es_after"],
                "ladder_level": decision["ladder_after"],
                "note": (
                    "Single-order MANUAL what-if; separate ledger, replay unchanged; "
                    "excludes earlier paper entries"
                ),
            },
        }
        # put participates in one transaction; no Desk.emit or executor is called.
        desk.store.write(lambda conn: desk.store.put("paper_orders", key, result, connection=conn))
        return result, False
