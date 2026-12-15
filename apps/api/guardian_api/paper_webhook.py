"""Optional TradingView alert intake for a paused custom paper strategy."""

import json
from hmac import compare_digest
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from guardian_api.desk import Desk, DeskError
from guardian_api.historical_paper import PaperDesk, current_session, instance_row, saved_order
from guardian_api.paper_storage import MODE, STEP, dump
from guardian_api.settings import Settings


class WebhookAlert(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    secret: SecretStr
    signal_id: str = Field(min_length=1, max_length=120)
    subscription_id: str = Field(min_length=1, max_length=80)
    cursor: int = Field(ge=0)
    side: Literal["buy", "sell"]


def webhook_router(paper: PaperDesk, settings: Settings) -> APIRouter:
    routes = APIRouter(prefix="/paper-webhook", tags=["Paper webhook"])

    @routes.post("/tradingview")
    def receive(alert: WebhookAlert, request: Request) -> dict[str, Any]:
        secret = settings.paper_webhook_secret
        if secret is None or not compare_digest(
            secret.get_secret_value().encode(), alert.secret.get_secret_value().encode()
        ):
            raise DeskError(403, "paper_webhook_not_authorized")
        desk: Desk = request.app.state.desk
        with desk.lock, paper.store.open(write=True) as db:
            row = instance_row(db, alert.subscription_id)
            key = row["id"]
            previous = db.execute(
                "SELECT body FROM paper_webhook_events WHERE instance_id=? AND signal_key=?",
                (key, alert.signal_id),
            ).fetchone()
            if previous:
                prior: dict[str, Any] = json.loads(previous["body"])
                if prior["cursor"] != alert.cursor or prior["side"] != alert.side:
                    raise DeskError(409, "idempotency_conflict")
                return prior
            if desk.settings["kill_switch"]:
                raise DeskError(409, "kill_switch")
            session = current_session(db)
            if (
                not row["strategy_id"].startswith("custom-")
                or row["status"] != "paused"
                or session is None
                or session["execution_mode"] != MODE
                or session["status"] != "paused"
                or session["id"] != row["session_id"]
                or session["market"] is None
                or session["cursor"] != alert.cursor
            ):
                raise DeskError(409, "paper_webhook_requires_paused_custom_replay")
            state = json.loads(row["checkpoint"])
            size = state["account"]["contracts"]
            if (
                state["pending"]
                or (alert.side == "buy" and size)
                or (alert.side == "sell" and not size)
            ):
                raise DeskError(409, "paper_webhook_position_conflict")
            state["order_count"] += 1
            order = {
                "id": state["order_count"],
                "ts": alert.cursor,
                "side": alert.side,
                "decision_bar_ts": alert.cursor - STEP,
                "status": "pending",
                "reason": "tradingview",
            }
            saved_order(db, key, order)
            signal = {**order, "source": "tradingview"}
            db.execute("INSERT INTO paper_signals VALUES (?,?,?)", (key, order["id"], dump(signal)))
            state["pending"] = order
            state["decision_equity"] = (
                json.loads(row["latest"])["equity"] if row["latest"] else state["account"]["cash"]
            )
            db.execute(
                "UPDATE paper_instances SET checkpoint=?,latest_signal=? WHERE id=?",
                (dump(state), dump(signal), key),
            )
            paper.advance(db, session, 1)
            filled = db.execute(
                "SELECT body FROM paper_fills WHERE instance_id=? AND order_id=?",
                (key, order["id"]),
            ).fetchone()
            if filled is None:
                raise DeskError(409, "paper_webhook_order_not_filled")
            result = {
                "simulated": True,
                "forwarded": False,
                "order_id": order["id"],
                "status": "filled",
                "fill": json.loads(filled["body"]),
                "cursor": alert.cursor,
                "side": alert.side,
            }
            db.execute(
                "INSERT INTO paper_webhook_events VALUES (?,?,?)",
                (key, alert.signal_id, dump(result)),
            )
            return result

    return routes
