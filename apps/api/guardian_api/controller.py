"""Deterministic proposals and simulated reduction execution; no real orders."""

from __future__ import annotations

import sqlite3
from decimal import ROUND_DOWN, Decimal
from typing import Any

from guardian_api.desk import Desk, DeskError, identifier
from guardian_api.explain import explain
from guardian_risk.ladder import ladder_level
from guardian_risk.snapshot import snapshot
from guardian_sim.strategies import mark


def propose(desk: Desk, conn: sqlite3.Connection) -> None:
    tick = desk.tick()
    level = tick.snapshot.ladder.level.value
    previous = desk.catalog.tick(max(0, tick.index - 1)).snapshot
    if level == "green":
        for old in desk.store.records("interventions"):
            if old["run_id"] == desk.state["run_id"] and old["status"] == "proposed":
                old.update(status="expired", decision_note="level_cleared")
                desk.store.put("interventions", old["id"], old, connection=conn)
                desk.emit(conn, "intervention", old)
    changed = level != previous.ladder.level.value
    if changed:
        desk.emit(conn, "ladder_change", {"level": level, "tick_index": tick.index})
    prior = {u.strategy_id: u for u in previous.usage}
    for usage in tick.snapshot.usage:
        first_breach = usage.breached and (
            usage.strategy_id not in prior or not prior[usage.strategy_id].breached
        )
        if not (changed or first_breach):
            continue
        kinds = []
        if usage.strategy_id == "MANUAL" and usage.breached:
            kinds = ["manual_review"]
        elif usage.strategy_id != "MANUAL":
            if (
                usage.strategy_id in tick.snapshot.ladder.targets
                and 0 < tick.snapshot.ladder.scale < 1
            ):
                kinds.append("scale")
            if level == "red":
                kinds.append("pause_entries")
        for kind in kinds:
            key = identifier(desk.state["run_id"], usage.strategy_id, kind, tick.index)
            if desk.store.get("interventions", key) is not None:
                continue
            status = "blocked" if desk.settings["kill_switch"] else "proposed"
            facts = {
                "simulated": True,
                "es95": tick.snapshot.report.es95,
                "budget": usage.budget,
                "used": usage.used,
                "utilisation": usage.utilization,
                "scale": tick.snapshot.ladder.scale,
                "coverage_valid": tick.snapshot.report.coverage_valid,
                "tick_index": tick.index,
            }
            facts.update(strategy_id=usage.strategy_id, kind=kind)
            explanation, explanation_source = explain(facts)
            item = {
                "simulated": True,
                "id": key,
                "idempotency_key": key,
                "run_id": desk.state["run_id"],
                "tick_index": tick.index,
                "kind": kind,
                "strategy_id": usage.strategy_id,
                "status": status,
                "level": level,
                "facts": facts,
                "explanation": explanation,
                "explanation_source": explanation_source,
                "supersedes_id": None,
                "superseded_by_id": None,
                "created_at": desk.ts(),
                "decided_at": None,
                "decided_by": None,
                "decision_note": "",
                "order_id": None,
            }
            for old in desk.store.records("interventions"):
                if (
                    old["run_id"] == item["run_id"]
                    and old["strategy_id"] == usage.strategy_id
                    and old["kind"] == kind
                    and old["status"] == "proposed"
                ):
                    if old["tick_index"] < tick.index:
                        old.update(
                            status="expired", superseded_by_id=key, decision_note="superseded"
                        )
                        item["supersedes_id"] = old["id"]
                        desk.store.put("interventions", old["id"], old, connection=conn)
                        desk.emit(conn, "intervention", old)
                    else:
                        item.update(
                            status="expired",
                            superseded_by_id=old["id"],
                            decision_note="older_trigger",
                        )
            desk.store.put("interventions", key, item, connection=conn)
            desk.emit(conn, "intervention", item)


def decide(
    desk: Desk, pid: str, approve: bool, note: str, *, actor: str = "user"
) -> tuple[dict[str, Any], bool]:
    with desk.lock:

        def commit(conn: sqlite3.Connection) -> tuple[dict[str, Any], bool]:
            item = desk.store.get("interventions", pid)
            if item is None:
                raise DeskError(404, "intervention_not_found")
            if item["run_id"] != desk.state["run_id"]:
                raise DeskError(409, "inactive_run")
            if approve and desk.settings["kill_switch"]:
                raise DeskError(409, "kill_switch")
            if approve and item["status"] == "executed":
                return item, True
            if not approve and item["status"] in ("rejected", "dismissed"):
                return item, True
            if item["status"] != "proposed":
                raise DeskError(409, "invalid_state")
            if approve and item["kind"] == "manual_review":
                raise DeskError(422, "manual_review_not_executable")
            if not approve:
                item["status"] = "dismissed" if item["kind"] == "manual_review" else "rejected"
            elif item["kind"] == "pause_entries":
                settings = {
                    **desk.settings,
                    "paused_entries": sorted(
                        set(desk.settings["paused_entries"]) | {item["strategy_id"]}
                    ),
                }
                desk.store.put("settings_state", "current", settings, connection=conn)
                desk.settings = settings
                item["status"] = "executed"
            else:
                if item["strategy_id"] == "MANUAL":
                    raise DeskError(422, "manual_not_executable")
                scale = float(item["facts"]["scale"])
                if not 0 < scale < 1:
                    raise DeskError(422, "invalid_scale")
                tick = desk.catalog.risk_tick(desk.state["tick_index"])
                trigger = desk.catalog.tick(item["tick_index"])
                legs = [p for p in tick.book if p.strategy_id == item["strategy_id"]]
                original = [p for p in trigger.book if p.strategy_id == item["strategy_id"]]
                if legs != original:
                    raise DeskError(409, "snapshot_changed")
                orders = []
                new_book = [p.model_copy(deep=True) for p in tick.book]
                for leg in new_book:
                    removed = sum(
                        o["filled_size"]
                        for o in desk.store.records("orders")
                        if o["run_id"] == item["run_id"]
                        and o["strategy_id"] == leg.strategy_id
                        and o["symbol"] == leg.instrument.symbol
                        and o["status"] == "filled"
                    )
                    remaining_leg = max(abs(leg.size) - removed, 0)
                    leg.size = remaining_leg if leg.size > 0 else -remaining_leg
                for p in legs:
                    oid = identifier(pid, p.instrument.symbol)
                    prior_orders = [
                        o
                        for o in desk.store.records("orders")
                        if o["run_id"] == item["run_id"]
                        and o["strategy_id"] == p.strategy_id
                        and o["symbol"] == p.instrument.symbol
                        and o["status"] == "filled"
                    ]
                    remaining = abs(p.size) - sum(o["filled_size"] for o in prior_orders)
                    step = (
                        desk.config.perp_lot_step
                        if p.instrument.kind.value == "perp"
                        else desk.config.option_lot_step
                    )
                    requested = Decimal(str(remaining)) * Decimal(str(1 - scale))
                    size = float((requested / step).to_integral_value(rounding=ROUND_DOWN) * step)
                    if size <= 0 or size > remaining:
                        raise DeskError(422, "below_lot_step")
                    price = mark(p.instrument, tick.market)
                    if price <= 0:
                        raise DeskError(422, "no_mark")
                    after = remaining - size
                    if after < 0:
                        raise DeskError(409, "reconciliation_failed")
                    order = {
                        "simulated": True,
                        "id": oid,
                        "client_order_id": oid,
                        "intervention_id": pid,
                        "run_id": item["run_id"],
                        "tick_index": tick.index,
                        "strategy_id": p.strategy_id,
                        "symbol": p.instrument.symbol,
                        "side": "sell" if p.size > 0 else "buy",
                        "size": size,
                        "filled_size": size,
                        "price": price,
                        "reduce_only": True,
                        "status": "filled",
                        "position_before": remaining,
                        "position_after": after,
                        "reconciled": True,
                        "fee": 0,
                        "slippage": 0,
                    }
                    desk.store.put("orders", oid, order, connection=conn)
                    desk.emit(conn, "order", order)
                    orders.append(oid)
                    for leg in new_book:
                        if (
                            leg.strategy_id == p.strategy_id
                            and leg.instrument.symbol == p.instrument.symbol
                        ):
                            leg.size = after if p.size > 0 else -after
                if not orders:
                    raise DeskError(422, "no_position")
                item.update(status="executed", order_id=orders[0], order_ids=orders)
                after_action = snapshot(
                    new_book,
                    tick.market,
                    desk.catalog.replay.seed,
                    scenarios=tick.snapshot.context.scenarios,
                    total_budget=tick.snapshot.budget,
                )
                item["after_action"] = {
                    "simulated": True,
                    "es95": after_action.report.es95,
                    "level": after_action.ladder.level.value,
                    "scope": "what-if only; frozen stream unchanged",
                    "strategies": [
                        {
                            "id": u.strategy_id,
                            "budget": u.budget,
                            "used": u.used,
                            "utilisation": u.utilization,
                            "level": ladder_level(u.utilization).value,
                        }
                        for u in after_action.usage
                    ],
                }
            item.update(decided_at=desk.ts(), decided_by=actor, decision_note=note)
            desk.store.put("interventions", pid, item, connection=conn)
            desk.emit(conn, "intervention", item, actor)
            return item, False

        prior_settings = dict(desk.settings)
        try:
            return desk.store.write(commit)
        except BaseException:
            desk.settings = prior_settings
            raise
