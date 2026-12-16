"""Guardian FastAPI application factory."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from guardian_api.catalog import Catalog
from guardian_api.connected_orders import connected_order_router
from guardian_api.db import create_engine_for, init_db
from guardian_api.decision_explorer import decision_explorer_router
from guardian_api.delta_demo import delta_demo_router
from guardian_api.desk import Desk, DeskError
from guardian_api.experience import (
    ExperienceDesk,
    Recording,
    experience_router,
    live_workspace_frame,
)
from guardian_api.historical_paper import PaperDesk
from guardian_api.intelligence import intelligence_router
from guardian_api.live_paper import LiveFeed, live_paper_router
from guardian_api.market_data import MarketStore
from guardian_api.marketplace import marketplace_router
from guardian_api.paper_demo import paper_demo_router
from guardian_api.paper_routes import paper_router
from guardian_api.paper_storage import MODE as HISTORICAL_PAPER_MODE
from guardian_api.paper_webhook import webhook_router
from guardian_api.rehearsal import Rehearsals
from guardian_api.routes import router
from guardian_api.settings import Enforcement, Mode, Settings, get_settings
from guardian_api.store import Store
from guardian_api.trading_bot import trading_bot_router
from guardian_api.unified_paper import unified_paper_router


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "guardian-api"
    replay_loaded: bool = False
    warm: bool = False
    enforcement_mode: Enforcement = "suggest"
    kill_switch: bool = False
    mode: Mode
    enforcement: Enforcement
    simulated: bool = Field(
        default=True,
        description="True unless this process is connected to real-money trading.",
    )


def _records_desk_errors(path: str) -> bool:
    return not path.startswith(
        (
            "/live/",
            "/delta-demo",
            "/marketplace",
            "/backtests",
            "/historical-paper",
            "/trading-bot",
            "/intelligence",
            "/paper-portfolio",
        )
    ) and path not in (
        "/prices",
        "/strategies",
        "/gate/decisions",
        "/paper-orders",
        "/preflight",
    )


def create_app(settings: Settings | None = None, *, catalog: Catalog | None = None) -> FastAPI:
    resolved = settings or get_settings()
    paper_path = resolved.historical_paper_db_path or resolved.db_path.with_name(
        "historical-paper.db"
    )
    if paper_path.resolve() in (resolved.db_path.resolve(), resolved.market_db_path.resolve()):
        raise ValueError("historical paper requires a separate SQLite file")
    experience = (
        ExperienceDesk(
            MarketStore(resolved.market_db_path), paper_path, Recording.configured(resolved)
        )
        if resolved.market_experience
        else None
    )
    paper = experience or PaperDesk(MarketStore(resolved.market_db_path), paper_path)
    live_enabled = resolved.live_feed_allowed
    live_paper = paper
    if experience is not None and live_enabled:
        live_path = paper_path.with_name(f"{paper_path.stem}-live{paper_path.suffix}")
        if live_path.resolve() in (
            paper_path.resolve(),
            resolved.db_path.resolve(),
            resolved.market_db_path.resolve(),
        ):
            raise ValueError("live paper requires a separate SQLite file")
        live_paper = PaperDesk(paper.market, live_path)
    live_feed = LiveFeed(
        live_paper,
        enabled=live_enabled,
        workspace=resolved.live_workspace,
        auto_start=resolved.starts_in_live_market,
    )

    rehearsals = (
        Rehearsals(
            live_paper,
            experience.tape,
            authorized=not resolved.public_deployment or resolved.delta_distribution_authorized,
            fit_budget=resolved.fit_budget_pct,
        )
        if experience is not None
        else None
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        paper.recover()
        if live_paper is not paper:
            live_paper.recover()
        engine = create_engine_for(resolved)
        init_db(engine)
        app.state.engine = engine
        store = Store(resolved.db_path)
        source = catalog or Catalog(artifact_path=resolved.replay_artifact_path)
        desk = Desk(store, source, resolved)
        if catalog is None and experience is None:
            desk.catalog.prepare(resolved.db_path.parent / "replay-cache")
        app.state.desk = desk
        live_feed.execution_lock = desk.lock
        live_feed.execution_halted = lambda: bool(desk.settings["kill_switch"])
        app.include_router(router(desk))

        def warm_contexts() -> None:
            with desk.lock:
                desk.catalog.replay.finish()

        async def clock() -> None:
            while experience is None:
                await asyncio.sleep(1 / desk.state["speed"])
                if (
                    catalog is None
                    and len(desk.catalog.replay.ticks) < desk.catalog.replay.clock.length
                ):
                    await asyncio.to_thread(warm_contexts)
                await asyncio.to_thread(desk.advance)

        def experience_tick() -> None:
            assert experience is not None
            with desk.lock:
                halted = bool(desk.settings["kill_switch"])
                experience.tick(halted)
                if rehearsals is not None:
                    rehearsals.tick(halted)

        async def paper_clock() -> None:
            while True:
                if experience is not None:
                    await asyncio.sleep(0.65)
                    await asyncio.to_thread(experience_tick)
                    continue
                current = await asyncio.to_thread(paper.session)
                if (
                    current is None
                    or current["execution_mode"] != HISTORICAL_PAPER_MODE
                    or current["status"] != "playing"
                ):
                    await asyncio.sleep(0.25)
                    continue
                await asyncio.sleep(1 / current["speed"])
                try:
                    await asyncio.to_thread(
                        paper.control_session,
                        "step",
                        current["id"],
                        current["cursor"],
                        1,
                        None,
                        worker=True,
                    )
                except DeskError as exc:
                    if exc.code not in ("stale_paper_session", "stale_paper_cursor"):
                        await asyncio.to_thread(
                            paper.pause_on_error, current["id"], current["cursor"], exc.code
                        )

        task = asyncio.create_task(clock())
        paper_task = asyncio.create_task(paper_clock())
        live_task = asyncio.create_task(live_feed.run()) if live_feed.enabled else None
        try:
            yield
        finally:
            if live_task is not None:
                live_task.cancel()
                with suppress(asyncio.CancelledError):
                    await live_task
            paper_task.cancel()
            with suppress(asyncio.CancelledError):
                await paper_task
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            # A cancelled to_thread call may still be completing an atomic tick.
            with desk.lock:
                store.close()
            engine.dispose()

    application = FastAPI(
        title="Guardian API",
        version="0.1.0",
        description="Portfolio-level risk desk for retail algo traders.",
        lifespan=lifespan,
    )
    if experience is not None:
        application.include_router(experience_router(experience, live=live_paper))
    if rehearsals is not None:
        application.include_router(rehearsals.router())
        application.mount("/timeline/runs/{rehearsal_key}", rehearsals)
    application.include_router(
        marketplace_router(resolved.market_db_path, paper.subscribed_ids, paper.owns_custom)
    )
    application.include_router(
        paper_router(
            paper,
            live_only=resolved.live_workspace or experience is not None,
            experience=experience is not None,
        )
    )
    application.include_router(paper_demo_router(paper, resolved))
    application.include_router(webhook_router(paper, resolved))
    application.include_router(live_paper_router(live_feed))
    application.include_router(delta_demo_router(resolved))
    if resolved.mode == "testnet" and not resolved.public_deployment:
        application.include_router(connected_order_router(resolved, paper))
    application.include_router(decision_explorer_router(paper))
    if live_paper is not paper:
        if experience is not None:
            application.include_router(
                experience_router(
                    experience,
                    live=live_paper,
                    live_frame=lambda: live_workspace_frame(
                        live_paper,
                        live_feed.market_snapshot(),
                        live_feed.quotes.snapshot(live_feed.clock()),
                    ),
                ),
                prefix="/live",
            )
        application.include_router(
            marketplace_router(
                resolved.market_db_path, live_paper.subscribed_ids, live_paper.owns_custom
            ),
            prefix="/live",
        )
        application.include_router(paper_router(live_paper, live_only=True), prefix="/live")
        application.include_router(decision_explorer_router(live_paper), prefix="/live")
        application.include_router(trading_bot_router(live_paper), prefix="/live")
        application.include_router(intelligence_router(live_paper), prefix="/live")
        application.include_router(
            unified_paper_router(live_paper, resolved.fit_budget_pct), prefix="/live"
        )
    application.include_router(trading_bot_router(paper))
    application.include_router(intelligence_router(paper))
    application.include_router(unified_paper_router(paper, resolved.fit_budget_pct))
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(DeskError)
    async def desk_error(request: Request, exc: DeskError) -> JSONResponse:
        if hasattr(request.app.state, "desk") and _records_desk_errors(request.url.path):
            await asyncio.to_thread(request.app.state.desk.error, exc.code)
        return JSONResponse(
            status_code=exc.status,
            content={"simulated": True, "code": exc.code, "message": exc.code},
        )

    @application.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if hasattr(request.app.state, "desk") and _records_desk_errors(request.url.path):
            await asyncio.to_thread(request.app.state.desk.error, f"http_{exc.status_code}")
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "simulated": True,
                "code": f"http_{exc.status_code}",
                "message": "Request not supported",
            },
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        if hasattr(request.app.state, "desk") and _records_desk_errors(request.url.path):
            await asyncio.to_thread(request.app.state.desk.error, "validation_error")
        return JSONResponse(
            status_code=422,
            content={
                "simulated": True,
                "code": "validation_error",
                "message": "Invalid request fields",
            },
        )

    def health() -> HealthResponse:
        desk = getattr(application.state, "desk", None)
        return HealthResponse(
            mode=resolved.mode,
            enforcement=resolved.enforcement,
            replay_loaded=desk is not None,
            warm=(
                desk is not None
                and len(desk.catalog.replay.ticks) == desk.catalog.replay.clock.length
            ),
            enforcement_mode=desk.settings["enforcement_mode"] if desk else resolved.enforcement,
            kill_switch=desk.settings["kill_switch"] if desk else False,
        )

    application.add_api_route(
        "/healthz",
        health,
        methods=["GET"],
        response_model=HealthResponse,
        tags=["system"],
        summary="Liveness probe",
    )
    application.add_api_route(
        "/health",
        health,
        methods=["GET"],
        response_model=HealthResponse,
        tags=["system"],
        summary="Liveness probe (alias of /healthz)",
    )
    return application


app = create_app()
