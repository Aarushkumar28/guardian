"""Custom Trading Bot draft, version, backtest and activation API."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from guardian_api.custom_rules import templates
from guardian_api.custom_store import CustomStore, saved_rule, validate_configuration
from guardian_api.desk import DeskError
from guardian_api.historical_paper import PaperDesk
from guardian_api.marketplace import BacktestRequest, backtestable, run_summary, start_backtest
from guardian_api.unified_paper import assess, marketplace_fit, read_book


class Activation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    allocated_capital: float = Field(ge=1, le=50_000)
    session_id: str = Field(min_length=1, max_length=80)
    request_id: str = Field(min_length=1, max_length=80)


class FitInput(BaseModel):
    allocated_capital: float = Field(ge=1, le=50_000, allow_inf_nan=False)


def trading_bot_router(paper: PaperDesk) -> APIRouter:
    routes = APIRouter(prefix="/trading-bot", tags=["Trading Bot"])
    store = CustomStore(paper.store, paper.market)

    @routes.get("/templates")
    def builder_templates() -> dict[str, Any]:
        return {"simulated": True, "templates": templates()}

    @routes.post("/validate")
    def validate(config: dict[str, Any]) -> dict[str, Any]:
        return {"simulated": True, **validate_configuration(paper.market, config)}

    @routes.get("")
    def index() -> dict[str, Any]:
        return {"simulated": True, "items": store.list()}

    @routes.post("")
    def create(config: dict[str, Any]) -> dict[str, Any]:
        return {"simulated": True, **store.save(config)}

    @routes.get("/{strategy_id}")
    def detail(strategy_id: str) -> dict[str, Any]:
        return {"simulated": True, **store.detail(strategy_id)}

    @routes.put("/{strategy_id}")
    def edit(strategy_id: str, config: dict[str, Any]) -> dict[str, Any]:
        return {"simulated": True, **store.save(config, strategy_id)}

    @routes.post("/{strategy_id}/versions")
    def publish(strategy_id: str) -> dict[str, Any]:
        return {"simulated": True, **store.publish(strategy_id)}

    @routes.get("/{strategy_id}/versions/{version}/datasets")
    def datasets(strategy_id: str, version: str) -> dict[str, Any]:
        with paper.store.open() as db:
            rule, _ = saved_rule(db, strategy_id, version, {})
        return {
            "simulated": True,
            "items": [
                d
                for d in paper.market.datasets(rule.spec.instrument, rule.spec.resolution)
                if backtestable(d) and d["observations"] > rule.spec.warmup_bars
            ],
        }

    @routes.post("/{strategy_id}/versions/{version}/backtests")
    def backtest(strategy_id: str, version: str, request: BacktestRequest) -> dict[str, Any]:
        if request.config:
            raise DeskError(422, "custom_config_is_immutable")
        with paper.store.open() as db:
            prepared = saved_rule(db, strategy_id, version, {})
        if prepared[0].spec.source_type != "custom":
            raise DeskError(404, "custom_version_not_found")
        return run_summary(start_backtest(paper.market, request, strategy_id, prepared))

    @routes.post("/{strategy_id}/versions/{version}/fit")
    def fit(strategy_id: str, version: str, body: FitInput) -> dict[str, Any]:
        if not strategy_id.startswith("custom-"):
            raise DeskError(404, "custom_version_not_found")
        with paper.store.open() as db:
            rule, config = saved_rule(db, strategy_id, version, {})
            book = read_book(db, int(datetime.now(UTC).timestamp()))
        base = assess(book, book.positions) if book.market and not book.unavailable else None
        return marketplace_fit(
            book,
            rule.spec.instrument,
            config.model_copy(update={"initial_capital": body.allocated_capital}),
            base,
        )

    @routes.post("/{strategy_id}/versions/{version}/activate")
    def activate(strategy_id: str, version: str, body: Activation) -> dict[str, Any]:
        if not strategy_id.startswith("custom-"):
            raise DeskError(404, "custom_version_not_found")
        return paper.subscribe(
            strategy_id,
            body.allocated_capital,
            {},
            body.request_id,
            version=version,
            session_id=body.session_id,
        )

    return routes
