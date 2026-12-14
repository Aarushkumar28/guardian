"""Authenticated signal gate using only existing deterministic risk evaluators."""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
import time
from decimal import ROUND_DOWN, Decimal
from typing import Any

from pydantic import ValidationError

from guardian_api.contracts import Signal
from guardian_api.desk import Desk, DeskError, identifier
from guardian_api.store import canonical
from guardian_risk.models import Instrument, InstrumentKind, Position
from guardian_risk.snapshot import snapshot


def evaluate(
    desk: Desk, strategy: str, raw: bytes, timestamp: str, signature: str
) -> tuple[dict[str, Any], bool]:
    secret = desk.config.gate_secret
    if secret is None:
        raise DeskError(503, "gate_secret_unconfigured")
    if len(raw) > 8192:
        raise DeskError(422, "body_too_large")
    try:
        age = abs(time.time() - float(timestamp))
    except ValueError as exc:
        raise DeskError(401, "invalid_timestamp") from exc
    if not age <= 300:
        raise DeskError(401, "stale_signature")
    digest = hmac.new(
        secret.get_secret_value().encode(), timestamp.encode() + b"." + raw, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(digest, signature):
        raise DeskError(401, "invalid_signature")
    try:
        signal = Signal.model_validate_json(raw)
    except ValidationError as exc:
        raise DeskError(422, "signal_invalid") from exc
    body = signal.model_dump(mode="json")
    body_hash = hashlib.sha256(canonical(body).encode()).hexdigest()
    key = identifier(strategy, signal.signal_id)
    with desk.lock:
        previous = desk.store.get("idempotency_keys", key)
        if previous is not None and previous["body_hash"] != body_hash:
            raise DeskError(409, "signal_id_conflict")
        if previous is not None and not desk.settings["kill_switch"]:
            cached_decision = desk.store.get("gate_decisions", previous["decision_id"])
            assert cached_decision is not None
            return cached_decision, True
        now = int(time.time() // 60)
        rate_key = f"gate-rate:{strategy}:{now}"
        rate = desk.store.get("settings_state", rate_key) or {"count": 0}
        if rate["count"] >= 30:
            raise DeskError(429, "rate_limit")
        tick = desk.catalog.risk_tick(desk.state["tick_index"])
        instruments = {p.instrument.symbol: p.instrument for p in tick.book}
        instruments.update(
            {
                u + "-PERP": Instrument(symbol=u + "-PERP", underlying=u, kind=InstrumentKind.PERP)
                for u in tick.market.spot
            }
        )
        instrument = instruments.get(signal.symbol)
        decision = "veto"
        reason = "unsupported_instrument"
        allowed = Decimal("0")
        facts: dict[str, Any] = {
            "simulated": True,
            "tick_index": tick.index,
            "evaluator": "existing_risk_snapshot",
            "coverage_valid": tick.snapshot.report.coverage_valid,
        }
        if desk.settings["kill_switch"]:
            reason = "kill_switch"
        elif strategy == "MANUAL":
            reason = "manual_suggest_only"
        elif strategy not in tick.snapshot.strategy_ids:
            reason = "unsupported_strategy"
        elif instrument is not None:
            step = (
                desk.config.perp_lot_step
                if instrument.kind == InstrumentKind.PERP
                else desk.config.option_lot_step
            )
            quantity = (signal.size / step).to_integral_value(rounding=ROUND_DOWN) * step
            if quantity <= 0:
                raise DeskError(422, "below_lot_step")
            held = next(
                (
                    p
                    for p in tick.book
                    if p.strategy_id == strategy and p.instrument.symbol == signal.symbol
                ),
                None,
            )
            remaining = abs(held.size) if held else 0.0
            if held:
                remaining -= sum(
                    o["filled_size"]
                    for o in desk.store.records("orders")
                    if o["run_id"] == desk.state["run_id"]
                    and o["strategy_id"] == strategy
                    and o["symbol"] == signal.symbol
                    and o["reduce_only"]
                    and o["status"] == "filled"
                )
            signed = float(quantity) * (1 if signal.side == "buy" else -1)
            if signal.reduce_only:
                if held is None or remaining < float(quantity) or held.size * signed >= 0:
                    raise DeskError(422, "reduce_only_invalid")
                decision, reason, allowed = "pass", "validated_reduction", quantity
            elif held and held.size * signed < 0 and float(quantity) > remaining:
                reason = "would_flip"
            elif tick.snapshot.ladder.level.value == "red":
                reason = "state_red"
            elif strategy in desk.settings["paused_entries"]:
                reason = "entries_paused"
            elif not tick.snapshot.report.coverage_valid:
                reason = "insufficient_stress_coverage"
            else:
                reason = "no_headroom"
                for fraction in (
                    Decimal("1"),
                    Decimal(".75"),
                    Decimal(".5"),
                    Decimal(".25"),
                    Decimal(".1"),
                ):
                    size = (quantity * fraction / step).to_integral_value(
                        rounding=ROUND_DOWN
                    ) * step
                    if size <= 0:
                        continue
                    extra = Position(
                        strategy_id=strategy,
                        instrument=instrument,
                        size=float(size) * (1 if signal.side == "buy" else -1),
                        avg_price=0,
                    )
                    evaluated = snapshot(
                        [*list(tick.book), extra],
                        tick.market,
                        desk.catalog.replay.seed,
                        scenarios=tick.snapshot.context.scenarios,
                        total_budget=tick.snapshot.budget,
                    )
                    usage = next(u for u in evaluated.usage if u.strategy_id == strategy)
                    facts["evaluated_es95"] = evaluated.report.es95
                    facts["strategy_utilisation"] = usage.utilization
                    if usage.utilization <= 1 and evaluated.ladder.utilization <= 1:
                        allowed = size
                        decision = "pass" if size == quantity else "scale"
                        reason = "within_limits"
                        break
        result = {
            "simulated": True,
            "forwarded": False,
            "advisory": True,
            "gate_decision_id": identifier(key, body_hash, desk.state["run_id"], tick.index),
            "decision": decision,
            "requested_size": float(signal.size),
            "allowed_size": float(allowed),
            "reason_code": reason,
            "explanation": (
                f"within limits at tick {tick.index}"
                if reason == "within_limits"
                else f"{decision}: {reason} at tick {tick.index}"
            ),
            "facts": facts,
            "signal_id": signal.signal_id,
            "strategy_id": strategy,
            "symbol": signal.symbol,
            "run_id": desk.state["run_id"],
            "tick_index": tick.index,
        }

        def commit(conn: sqlite3.Connection) -> None:
            desk.store.put(
                "settings_state", rate_key, {"count": rate["count"] + 1}, connection=conn
            )
            desk.store.put("gate_decisions", result["gate_decision_id"], result, connection=conn)
            if previous is None:
                desk.store.put(
                    "idempotency_keys",
                    key,
                    {"body_hash": body_hash, "decision_id": result["gate_decision_id"]},
                    connection=conn,
                )
            desk.emit(conn, "gate_decision", result, "gate")
            # Entry forwarding is intentionally absent. The Gate records a proposal,
            # not a fabricated exchange fill; auto forwarding is outside this replay executor.

        desk.store.write(commit)
        return result, False
