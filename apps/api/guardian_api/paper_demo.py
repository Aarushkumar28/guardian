"""Recorded demo playback and approvals on the paper ledger."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from guardian_api.desk import Desk, DeskError
from guardian_api.historical_paper import (
    PaperDesk,
    current_session,
    instance_rows,
    log_lifecycle,
    saved_order,
    session_view,
)
from guardian_api.historical_shocks import dated_shocks
from guardian_api.paper_storage import LIVE_MODE, MODE, STEP, dump
from guardian_api.settings import Settings
from guardian_api.unified_paper import PaperBook, assess, read_book

DAY = 86400
DEMO_CAPITAL = 10000
RISK_WARNING = 0.8
CUT_FRACTION = 0.5


class StepInput(BaseModel):
    auto_paper_cut: bool = False


class Decision(BaseModel):
    snapshot_id: str
    action: Literal["approve", "reject"]


def shock_ends(paper: PaperDesk) -> list[int]:
    return [
        int(datetime.fromisoformat(item["date"]).replace(tzinfo=UTC).timestamp()) + DAY
        for item in dated_shocks(paper.market)["rows"]
    ]


def proposal(
    book: PaperBook,
    *,
    trigger: bool = False,
    fraction: float = CUT_FRACTION,
    indicative: bool = False,
    target: str | None = None,
    eligible_ids: set[str] | None = None,
) -> dict[str, Any] | None:
    if not book.market or not book.session:
        return None
    live = book.session["execution_mode"] == LIVE_MODE
    if (live and book.unavailable) or (
        not live and not indicative and book.session["status"] != "paused"
    ):
        return None
    base = assess(book, book.positions)
    before = base.report.es95
    if not trigger and before < book.budget * RISK_WARNING:
        return None
    cuts = {}
    positions = []
    for position in book.positions:
        key = position.strategy_id
        lot = book.contracts[position.instrument.symbol].lot
        cut = int(position.size * fraction // lot) * lot
        if (
            key
            and key != "MANUAL"
            and cut
            and target in (None, key)
            and (eligible_ids is None or key in eligible_ids)
        ):
            cuts[key] = cut
            position = position.model_copy(update={"size": position.size - cut})
        positions.append(position)
    if not cuts:
        return None
    after = assess(book, positions, base.context.scenarios).report.es95
    if live and after >= before:
        return None
    return {
        "simulated": True,
        "snapshot_id": book.revision,
        "before": before,
        "after": after,
        "cuts": cuts,
        "reason": "Reduce open strategy positions after the recorded market shock."
        if trigger
        else "Reduce open strategy positions because estimated loss is close to your limit.",
    }


def queue_cuts(db: sqlite3.Connection, cuts: dict[str, int], cursor: int) -> list[tuple[str, int]]:
    orders = []
    for row in instance_rows(db):
        key = row["id"]
        if key not in cuts:
            continue
        state = json.loads(row["checkpoint"])
        pending = state["pending"]
        if pending:
            pending["status"] = "canceled"
            saved_order(db, key, pending)
        state["order_count"] += 1
        order = {
            "id": state["order_count"],
            "ts": cursor,
            "decision_bar_ts": cursor - STEP,
            "side": "sell",
            "reason": "guardian_reduce",
            "status": "pending",
            "reduce_contracts": cuts[key],
        }
        state["pending"] = order
        saved_order(db, key, order)
        db.execute(
            "UPDATE paper_instances SET checkpoint=?,status='paused' WHERE id=?", (dump(state), key)
        )
        log_lifecycle(db, key, cursor, "guardian_reduce", "paused", "reduce_only")
        orders.append((key, order["id"]))
    return orders


def paper_demo_router(paper: PaperDesk, settings: Settings) -> APIRouter:
    routes = APIRouter(prefix="/paper-demo", tags=["Recorded Guardian demo"])

    @routes.get("/config")
    def config() -> dict[str, Any]:
        choices = paper.dataset_options()
        latest = [
            max(item["finalized_end"] for item in items) for items in choices.values() if items
        ]
        return {
            "simulated": True,
            "currency": settings.display_currency,
            "rate": settings.usd_inr_rate,
            "rate_date": settings.usd_inr_date.isoformat(),
            "source": settings.usd_inr_source,
            "auto_enabled": settings.paper_demo_auto,
            "live_workspace": settings.live_workspace,
            "market_experience": settings.market_experience,
            "live_market_default": settings.starts_in_live_market,
            "webhook_enabled": settings.paper_webhook_secret is not None,
            "latest": min(latest) if len(latest) == len(choices) else None,
        }

    @routes.get("/advice")
    def advice(request: Request) -> dict[str, Any]:
        desk: Desk = request.app.state.desk
        with desk.lock, paper.store.open() as db:
            book = read_book(db, int(datetime.now(UTC).timestamp()))
            history = [
                row
                for row in desk.store.audits(0, 1000, None)
                if row["type"] in ("paper_suggestion", "paper_executed", "paper_rejected")
            ]
            previous = [
                event for event in history if event["payload"].get("snapshot_id") == book.revision
            ]
            suggestion = None
            if not any(event["type"] != "paper_suggestion" for event in previous):
                suggestion = previous[-1]["payload"] if previous else proposal(book)
            return {"simulated": True, "suggestion": suggestion, "history": history[-10:]}

    @routes.post("/open")
    def open_demo(request: Request) -> dict[str, Any]:
        if settings.live_workspace or settings.market_experience:
            raise DeskError(409, "recorded_replay_disabled_in_live_workspace")
        desk: Desk = request.app.state.desk
        with desk.lock:
            if desk.settings["kill_switch"]:
                raise DeskError(409, "kill_switch")
            existing = paper.session()
            if existing:
                return existing
            choices = paper.dataset_options()
            if not all(choices.values()):
                raise DeskError(409, "recorded_demo_data_required")
            pair = {
                symbol: max(items, key=lambda item: (item["finalized_end"], item["observations"]))
                for symbol, items in choices.items()
            }
            end = min(item["finalized_end"] for item in pair.values())
            earliest = max(item["request"]["start"] for item in pair.values())
            shock = next(
                (ts for ts in reversed(shock_ends(paper)) if earliest + 8 * DAY < ts < end), None
            )
            if shock is None:
                raise DeskError(409, "recorded_demo_shock_required")
            start = shock - 8 * DAY
            session = paper.new_session(
                {symbol: item["id"] for symbol, item in pair.items()}, start, end
            )
            assert session is not None
            key = "alpha-trend-btc"
            item = paper.subscribe(key, DEMO_CAPITAL, {}, f"guardian-demo-{key}")
            paper.control_strategy(item["id"], "start", None)
            for _ in range(7):
                session = paper.control_session(
                    "step", session["id"], session["cursor"], DAY // STEP, None
                )
                assert session is not None
            return session

    @routes.post("/step")
    def step(request: Request, body: StepInput | None = None) -> dict[str, Any]:
        desk: Desk = request.app.state.desk
        if settings.market_experience:
            raise DeskError(409, "use_market_playback_controls")
        auto = body is not None and body.auto_paper_cut
        with desk.lock:
            if desk.settings["kill_switch"]:
                raise DeskError(409, "kill_switch")
            if auto and not settings.paper_demo_auto:
                raise DeskError(409, "paper_auto_disabled")
            with paper.store.open(write=True) as db:
                row = current_session(db)
                if row is None or row["execution_mode"] != MODE or row["status"] != "paused":
                    raise DeskError(409, "paused_replay_required")
                target = next(
                    (ts for ts in shock_ends(paper) if row["cursor"] < ts < row["end"]), None
                )
                if target is None:
                    raise DeskError(409, "no_later_shock")
                paper.advance(db, row, (target - row["cursor"]) // STEP)
                book = read_book(db, target)
                suggestion = proposal(book, trigger=True)
                session = session_view(current_session(db))
            if suggestion:
                desk.store.audit(
                    datetime.fromtimestamp(target, UTC).isoformat(),
                    "paper_suggestion",
                    "system",
                    "recorded_shock",
                    suggestion,
                    target,
                )
            result = None
            if auto and suggestion:
                result = apply_decision(
                    Decision(snapshot_id=suggestion["snapshot_id"], action="approve"),
                    desk,
                    actor="system",
                )
                session = paper.session()
            return {
                "simulated": True,
                "session": session,
                "suggestion": suggestion,
                "result": result,
            }

    @routes.post("/decision")
    def decide(body: Decision, request: Request) -> dict[str, Any]:
        if settings.market_experience:
            raise DeskError(409, "use_market_reduction_preview")
        return apply_decision(body, request.app.state.desk, actor="user")

    def apply_decision(body: Decision, desk: Desk, *, actor: str) -> dict[str, Any]:
        with desk.lock:
            prior = desk.store.audits(0, 1000, None)
            for event in prior:
                if (
                    event["type"] in ("paper_rejected", "paper_executed")
                    and event["payload"].get("snapshot_id") == body.snapshot_id
                ):
                    return dict(event["payload"])
            if desk.settings["kill_switch"]:
                raise DeskError(409, "kill_switch")
            with paper.store.open(write=True) as db:
                book = read_book(db, int(datetime.now(UTC).timestamp()))
                if book.session is not None and book.session["execution_mode"] == LIVE_MODE:
                    raise DeskError(409, "live_recommendations_suggest_only")
                if book.revision != body.snapshot_id or book.session is None:
                    raise DeskError(409, "snapshot_changed")
                shock = any(
                    event["type"] == "paper_suggestion"
                    and event["payload"].get("snapshot_id") == body.snapshot_id
                    for event in prior
                )
                suggestion = proposal(book, trigger=shock)
                if suggestion is None:
                    raise DeskError(409, "no_paper_suggestion")
                cursor = book.session["cursor"]
                result = {**suggestion, "status": "rejected", "fills": []}
                if body.action == "approve":
                    orders = queue_cuts(db, suggestion["cuts"], cursor)
                    paper.advance(db, book.session, 1)
                    for key, order_id in orders:
                        fill = db.execute(
                            "SELECT body FROM paper_fills WHERE instance_id=? AND order_id=?",
                            (key, order_id),
                        ).fetchone()
                        if fill is None:
                            raise DeskError(409, "paper_reduction_not_filled")
                        result["fills"].append(json.loads(fill["body"]))
                    result["status"] = "executed"
                kind = "paper_executed" if body.action == "approve" else "paper_rejected"
            desk.store.audit(
                datetime.fromtimestamp(cursor, UTC).isoformat(),
                kind,
                actor,
                "recorded_shock",
                result,
                cursor,
            )
            return result

    return routes
