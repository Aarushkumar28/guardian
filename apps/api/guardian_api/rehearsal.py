"""Bounded, isolated historical sessions using the existing paper execution desk."""

import json
import sqlite3
from collections import OrderedDict
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.types import Receive, Scope, Send

from guardian_api.custom_store import saved_rule
from guardian_api.decision_explorer import decision_explorer_router
from guardian_api.desk import DeskError
from guardian_api.experience import (
    DAY,
    ExperienceDesk,
    Recording,
    experience_router,
    scenario_windows,
)
from guardian_api.historical_paper import PaperDesk, current_session, instance_rows
from guardian_api.live_paper import (
    PUBLICATION_GRACE,
    SYMBOLS,
    WORKSPACE_SYMBOLS,
    DeltaReadError,
    public_history,
)
from guardian_api.market_data import HistoryError, HistoryWindow, ingest
from guardian_api.marketplace import marketplace_router
from guardian_api.paper_routes import paper_router
from guardian_api.paper_storage import MODE, STEP, dump
from guardian_api.trading_bot import trading_bot_router
from guardian_api.unified_paper import assess, read_book, unified_paper_router


class RehearsalInput(BaseModel):
    days: Literal[1, 7, 12, 30] = 30
    start: int | None = None
    end: int | None = None
    event: str | None = None
    source_run: str | None = None
    portfolio: bool = True
    fast: bool = False


class TimelineControl(BaseModel):
    action: Literal["play", "pause", "step", "speed", "fast"]
    speed: Literal[1, 5, 10] = 1


class RehearsalDesk(ExperienceDesk):
    bounded_replay = True
    event_label: str | None = None
    stop_at: int | None = None

    def advance(
        self, db: sqlite3.Connection, row: sqlite3.Row, count: int, *, halted: bool = False
    ) -> None:
        boundary = self.stop_at or row["end"]
        count = min(count, (boundary - row["cursor"]) // STEP)
        cursor = row["cursor"]
        while count:
            # Fixed UTC six-hour checkpoints keep watch and fast results comparable.
            next_risk = (cursor // (6 * 3600) + 1) * (6 * 3600)
            batch = min(count, (next_risk - cursor) // STEP)
            fresh = current_session(db)
            assert fresh is not None
            super().advance(db, fresh, batch, halted=halted)
            cursor += batch * STEP
            count -= batch
            if cursor in (next_risk, row["end"]):
                book = read_book(db, 0)
                if book.market is not None:
                    risk = assess(book, book.positions)
                    db.execute(
                        "INSERT OR REPLACE INTO timeline_risk VALUES (?,?,?)",
                        (cursor, risk.report.es95, risk.ladder.level.value),
                    )
        if self.stop_at is not None and cursor >= self.stop_at:
            db.execute(
                "UPDATE paper_sessions SET status='paused' WHERE id=? AND status='playing'",
                (row["id"],),
            )
            self.stop_at = None

    def frame(self) -> dict[str, Any]:
        frame = super().frame()
        with self.store.open() as db:
            row = current_session(db)
            assert row is not None
            frame.update(start=self.tape.opening, end=row["end"], scenario=self.event_label)
            frame["fills"] = db.execute("SELECT COUNT(*) FROM paper_fills").fetchone()[0]
            frame["signals"] = db.execute("SELECT COUNT(*) FROM paper_signals").fetchone()[0]
            if row["status"] == "completed":
                frame["scenario_curve"] = [
                    {"ts": r[0], "value": r[1], "drawdown": r[2]}
                    for r in db.execute(
                        """SELECT ts,equity,1-equity/MAX(equity) OVER (ORDER BY ts)
                           FROM (SELECT ts,json_extract(body,'$.equity') equity
                           FROM paper_account_marks WHERE session_id=?) ORDER BY ts""",
                        (row["id"],),
                    )
                ]
                frame["market_returns"] = {
                    symbol: bars[-1].close
                    / bars[(self.tape.opening - self.tape.start) // STEP].open
                    - 1
                    for symbol, bars in self.tape.bars.items()
                }

            frame["risk_checkpoints"] = [
                dict(r)
                for r in db.execute(
                    "SELECT ts, es95, level FROM timeline_risk WHERE es95>0 "
                    "ORDER BY es95 DESC, ts LIMIT 5"
                )
            ]
            frame["overlap_events"] = (
                [
                    dict(r)
                    for r in db.execute(
                        """SELECT m.ts, json_extract(d.body,'$.instrument') AS instrument,
                              COUNT(*) AS strategies,
                              SUM(ABS(json_extract(m.body,'$.exposure_notional'))) AS gross
                       FROM paper_marks m JOIN paper_instances i ON i.id=m.instance_id
                       JOIN paper_subscriptions s ON s.id=i.subscription_id
                       JOIN paper_definitions d ON d.id=s.strategy_id AND d.version=s.version
                       WHERE i.session_id=? AND json_extract(m.body,'$.contracts') != 0
                       GROUP BY m.ts, instrument, (json_extract(m.body,'$.contracts') > 0)
                       HAVING COUNT(*) >= 2 ORDER BY gross DESC, m.ts LIMIT 5""",
                        (row["id"],),
                    )
                ]
                if row["status"] == "completed"
                else []
            )
            frame["risk_events"] = (
                [
                    dict(r)
                    for r in db.execute(
                        """SELECT ts, loss FROM (
                        SELECT ts, equity - LAG(equity) OVER (ORDER BY ts) AS loss FROM (
                            SELECT ts, CAST(json_extract(body,'$.equity') AS REAL) AS equity
                            FROM paper_account_marks WHERE session_id=?
                        )
                    ) WHERE loss < 0 ORDER BY loss, ts LIMIT 5""",
                        (row["id"],),
                    )
                ]
                if row["status"] in ("paused", "completed")
                else []
            )
        return frame


class Rehearsals:
    def __init__(
        self, live: PaperDesk, recorded: ExperienceDesk, *, authorized: bool, fit_budget: float
    ) -> None:
        self.live = live
        self.recorded = recorded
        self.recording = recorded.tape
        self.authorized = authorized
        self.fit_budget = fit_budget
        self.directory = TemporaryDirectory(prefix="guardian-rehearsal-")
        self.runs: OrderedDict[str, tuple[RehearsalDesk, FastAPI]] = OrderedDict()
        self.lock = Lock()

    def tape(self, body: RehearsalInput, now: datetime) -> Recording:
        cutoff = (int(now.timestamp()) - PUBLICATION_GRACE) // STEP * STEP
        end = cutoff if body.end is None else body.end
        start = end - body.days * DAY if body.start is None else body.start
        event_label = None
        if body.event:
            if self.recording.synthetic:
                raise DeskError(409, "recorded_events_unavailable")
            _, windows = scenario_windows(self.recording)
            window = next(
                (w for w in windows if w["checksum"] == body.event and w["observed"]), None
            )
            if window is None:
                raise DeskError(404, "historical_scenario_not_found")
            start, end = window["start"], window["end"]
            event_label = window["label"]
        if start % STEP or end % STEP or not STEP <= end - start <= 30 * DAY or end > cutoff:
            raise DeskError(422, "invalid_paper_range")
        warm = start - 7 * DAY - STEP
        archive = self.recording
        tape = Recording.__new__(Recording)
        tape.start, tape.opening, tape.end = warm, start, end
        tape.synthetic, tape.archive, tape.reusable = False, None, None
        tape.retrieved = now
        tape.event_label = event_label
        tape.bars, tape.contracts = {}, {}
        with public_history(attempts=4) as reader:
            tape.source_endpoint = reader.source_endpoint
            for symbol in WORKSPACE_SYMBOLS:
                if (
                    not archive.synthetic
                    and archive.source_endpoint == reader.source_endpoint
                    and symbol in archive.bars
                    and archive.start <= warm < end <= archive.end
                ):
                    tape.bars[symbol] = archive.bars[symbol][
                        (warm - archive.start) // STEP : (end - archive.start) // STEP
                    ]
                    tape.contracts[symbol] = archive.contracts[symbol]
                    continue
                if symbol not in SYMBOLS:
                    continue
                request = HistoryWindow(symbol, "5m", warm, end)
                try:
                    report = ingest(reader, self.live.market, request, now=now, incremental=True)
                except (DeltaReadError, HistoryError) as exc:
                    raise DeskError(503, "rehearsal_history_unavailable") from exc
                tape.bars[symbol] = self.live.market.bars(request)
                tape.contracts[symbol] = report.contract
                if report.validation_failures or [bar.ts for bar in tape.bars[symbol]] != list(
                    range(warm, end, STEP)
                ):
                    raise DeskError(409, "rehearsal_candle_gap")
        return tape

    def create(self, body: RehearsalInput, request: Request) -> dict[str, Any]:
        if not self.authorized:
            raise DeskError(403, "rehearsal_history_unavailable")
        source = self.live
        if body.source_run == "recorded":
            source = self.recorded
        elif body.source_run:
            with self.lock:
                previous = self.runs.get(body.source_run)
            if not previous:
                raise DeskError(404, "rehearsal_not_found")
            source = previous[0]
        with source.store.open() as db:
            rows = instance_rows(db)
            strategies = [
                row
                for row in rows
                if body.portfolio
                and (
                    (not row["released"] and row["status"] in ("running", "paused"))
                    or (body.source_run is not None and row["last_action"] == "session_complete")
                )
            ]
            drafts = db.execute("SELECT * FROM custom_drafts").fetchall()
            versions = db.execute(
                "SELECT * FROM paper_definitions WHERE id LIKE 'custom-%'"
            ).fetchall()
        if body.portfolio and not strategies:
            raise DeskError(409, "rehearsal_no_active_strategies")
        with self.lock:
            if len(self.runs) >= 8:
                raise DeskError(409, "rehearsal_capacity")
        tape = self.tape(body, datetime.now(UTC))
        result = self.start(
            tape,
            strategies,
            drafts,
            versions,
            request.app.state.desk,
            fast=body.fast,
        )
        if body.source_run:
            prior = source.session()
            if prior and prior["status"] == "playing":
                source.control_session("pause", prior["id"], None, 1, None)
        return result

    def start(
        self,
        tape: Recording,
        strategies: list[Any],
        drafts: list[Any],
        versions: list[Any],
        risk_desk: Any,
        *,
        fast: bool,
        stop_at: int | None = None,
        autoplay: bool = False,
    ) -> dict[str, Any]:
        key = uuid4().hex
        desk = RehearsalDesk(self.live.market, Path(self.directory.name) / f"{key}.db", tape)
        desk.stop_at = stop_at
        desk.event_label = tape.event_label
        desk.store.initialize()
        session = desk._open_session(
            {symbol: tape.source_endpoint for symbol in tape.bars},
            {k: asdict(c) for k, c in tape.contracts.items()},
            tape.opening - STEP,
            tape.end,
            MODE,
        )
        assert session is not None
        with desk.store.open(write=True) as db:
            db.execute("CREATE TABLE timeline_risk (ts INTEGER PRIMARY KEY, es95 REAL, level TEXT)")
            db.execute("CREATE TABLE experience_decisions (id TEXT PRIMARY KEY, body TEXT)")
            db.execute("CREATE TABLE scenario_experiments (id TEXT PRIMARY KEY, body TEXT)")
            for table, rows in (("custom_drafts", drafts), ("paper_definitions", versions)):
                if rows:
                    columns = ",".join(rows[0].keys())
                    placeholders = ",".join("?" for _ in rows[0])
                    db.executemany(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", rows)
            row = current_session(db)
            assert row is not None
            desk.advance(db, row, 1)
        for strategy in strategies:
            config = json.loads(strategy["config"])
            instance = desk.subscribe(
                strategy["strategy_id"],
                strategy["initial"],
                config,
                uuid4().hex,
                version=strategy["version"],
                session_id=session["id"],
            )
            with desk.store.open(write=True) as db:
                rule, _ = saved_rule(db, strategy["strategy_id"], strategy["version"], config)
                for bar in tape.bars[rule.spec.instrument]:
                    if bar.ts >= tape.opening:
                        break
                    rule.evaluate(bar.close, False)
                row = db.execute(
                    "SELECT checkpoint FROM paper_instances WHERE id=?",
                    (instance["strategy_instance_id"],),
                ).fetchone()
                state = json.loads(row["checkpoint"])
                state["rule"] = rule.checkpoint()
                db.execute(
                    "UPDATE paper_instances SET checkpoint=? WHERE id=?",
                    (dump(state), instance["strategy_instance_id"]),
                )

        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        app.state.desk = risk_desk

        @app.exception_handler(DeskError)
        async def error(_: Request, exc: DeskError) -> JSONResponse:
            return JSONResponse({"code": exc.code, "simulated": True}, status_code=exc.status)

        app.include_router(experience_router(desk))
        app.include_router(paper_router(desk, live_only=True, experience=True))
        app.include_router(trading_bot_router(desk))
        app.include_router(
            marketplace_router(desk.market.path, desk.subscribed_ids, desk.owns_custom)
        )
        app.include_router(decision_explorer_router(desk))
        app.include_router(unified_paper_router(desk, self.fit_budget))

        @app.post("/control")
        def control(body: TimelineControl) -> dict[str, Any]:
            with risk_desk.lock, desk.store.open(write=True) as db:
                row = current_session(db)
                assert row is not None
                if row["status"] == "completed":
                    raise DeskError(409, "rehearsal_completed")
                if body.action == "step":
                    if row["status"] != "paused":
                        raise DeskError(409, "stale_paper_cursor")
                    desk.advance(db, row, 1, halted=bool(risk_desk.settings["kill_switch"]))
                elif body.action == "speed":
                    db.execute("UPDATE paper_sessions SET speed=?", (body.speed,))
                else:
                    db.execute(
                        "UPDATE paper_sessions SET status=?,speed=?",
                        (
                            "paused" if body.action == "pause" else "playing",
                            1
                            if body.action == "play" and row["speed"] > 10
                            else 60
                            if body.action == "fast"
                            else row["speed"],
                        ),
                    )
                fresh = current_session(db)
                assert fresh is not None
                return {
                    "simulated": True,
                    "state": fresh["status"],
                    "as_of": fresh["cursor"],
                    "speed": fresh["speed"],
                }

        @app.post("/rewind")
        def rewind(at: int | None = None, autoplay: bool = False) -> dict[str, Any]:
            if at is not None and (at % STEP or not tape.opening < at <= tape.end):
                raise DeskError(422, "invalid_paper_range")
            return self.start(
                tape,
                strategies,
                drafts,
                versions,
                risk_desk,
                fast=at is not None,
                stop_at=at,
                autoplay=autoplay,
            )

        if fast or autoplay:
            with desk.store.open(write=True) as db:
                db.execute(
                    "UPDATE paper_sessions SET status='playing',speed=?",
                    (60 if fast else 1,),
                )
        with self.lock:
            if len(self.runs) >= 8:
                raise DeskError(409, "rehearsal_capacity")
            self.runs[key] = desk, app
        return {"simulated": True, "key": key, "start": tape.opening, "end": tape.end}

    def tick(self, halted: bool) -> None:
        with self.lock:
            runs = list(self.runs.values())
        for desk, _ in runs:
            try:
                desk.tick(halted)
            except DeskError as exc:
                session = desk.session()
                if session:
                    desk.pause_on_error(session["id"], session["cursor"], exc.code)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        key = scope.get("path_params", {}).get("rehearsal_key")
        with self.lock:
            run = self.runs.get(key)
        if run is None:
            response = JSONResponse({"code": "rehearsal_not_found", "simulated": True}, 404)
            await response(scope, receive, send)
            return
        await run[1](scope, receive, send)

    def router(self) -> APIRouter:
        router = APIRouter(prefix="/timeline")
        router.post("/start")(self.create)
        return router
