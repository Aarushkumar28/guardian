"""HTTP contracts for the observed-history paper session."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from guardian_api.desk import DeskError
from guardian_api.historical_paper import PaperDesk
from guardian_api.marketplace import Digest


class PaperInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Subscribe(PaperInput):
    strategy_id: str = Field(min_length=1, max_length=80)
    allocated_capital: float = Field(ge=1, le=50_000)
    config: dict[str, Any] = Field(default_factory=dict)
    request_id: str = Field(min_length=1, max_length=80)
    execution_mode: Literal["historical_paper_replay"] = "historical_paper_replay"


class SessionInput(PaperInput):
    datasets: dict[str, Digest]
    start: int = Field(ge=0)
    end: int = Field(gt=0)


class StrategyControl(PaperInput):
    action: Literal["start", "pause", "resume", "stop"]
    policy: Literal["retain", "close"] | None = None


class SessionControl(PaperInput):
    action: Literal["play", "pause", "step", "speed"]
    session_id: str = Field(min_length=1, max_length=80)
    cursor: int | None = Field(default=None, ge=0)
    count: int = Field(default=1, ge=1, le=1440)
    speed: int | None = Field(default=None, ge=1, le=60)


def paper_router(
    paper: PaperDesk, *, live_only: bool = False, experience: bool = False
) -> APIRouter:
    routes = APIRouter(prefix="/historical-paper", tags=["Historical paper replay"])

    @routes.get("/datasets")
    def datasets() -> dict[str, Any]:
        return {"simulated": True, "items": paper.dataset_options()}

    @routes.get("/account")
    def account() -> dict[str, Any]:
        return paper.account()

    @routes.get("/sessions/{session_id}/equity")
    def account_equity(session_id: str) -> dict[str, Any]:
        return {"simulated": True, "items": paper.account_history(session_id)}

    @routes.get("/session")
    def session_status() -> dict[str, Any]:
        return paper.session() or {"simulated": True, "id": None}

    @routes.post("/sessions")
    def create_session(body: SessionInput) -> dict[str, Any] | None:
        if live_only:
            raise DeskError(409, "recorded_replay_disabled_in_live_workspace")
        return paper.new_session(body.datasets, body.start, body.end)

    @routes.post("/session/control")
    def session_control(body: SessionControl) -> dict[str, Any] | None:
        if experience:
            raise DeskError(409, "use_market_playback_controls")
        return paper.control_session(
            body.action, body.session_id, body.cursor, body.count, body.speed
        )

    @routes.get("/subscriptions")
    def subscriptions() -> dict[str, Any]:
        return {"simulated": True, "items": paper.subscriptions()}

    @routes.post("/subscriptions")
    def subscribe(body: Subscribe) -> dict[str, Any]:
        return paper.subscribe(
            body.strategy_id, body.allocated_capital, body.config, body.request_id
        )

    @routes.get("/subscriptions/{subscription_id}")
    def strategy(
        subscription_id: str,
        stride: Annotated[int, Query(ge=1, le=10_000)] = 1,
    ) -> dict[str, Any]:
        return paper.detail(subscription_id, stride)

    @routes.post("/subscriptions/{subscription_id}/control")
    def strategy_control(subscription_id: str, body: StrategyControl) -> dict[str, Any]:
        return paper.control_strategy(subscription_id, body.action, body.policy)

    return routes
