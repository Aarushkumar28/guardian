"""HTTP and WebSocket delivery for the local simulated risk desk."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Request, Response, WebSocket, WebSocketDisconnect

from guardian_api.contracts import (
    Decision,
    Kill,
    PaperOrder,
    Preflight,
    Preview,
    Reset,
    Seek,
    Speed,
    UpdateSettings,
)
from guardian_api.controller import decide
from guardian_api.desk import Desk, DeskError
from guardian_api.gate import evaluate


def router(desk: Desk) -> APIRouter:
    routes = APIRouter()

    @routes.get("/paper-orders")
    def paper_orders() -> dict[str, Any]:
        with desk.lock:
            return {
                "simulated": True,
                "run_id": desk.state["run_id"],
                "items": [
                    o
                    for o in desk.store.records("paper_orders")
                    if o["run_id"] == desk.state["run_id"]
                ],
            }

    @routes.post("/paper-orders")
    def paper_entry(body: PaperOrder, response: Response) -> dict[str, Any]:
        from guardian_api.paper import place_paper_order

        result, repeated = place_paper_order(desk, body)
        response.headers["Idempotent-Replay"] = str(repeated).lower()
        return result

    @routes.post("/preflight")
    def order_preflight(body: Preflight) -> dict[str, Any]:
        from guardian_api.preflight import preflight

        return preflight(desk, body)

    @routes.get("/prices")
    def price_series(
        symbol: str = "BTC-PERP", start_tick: int = 0, end_tick: int | None = None
    ) -> dict[str, Any]:
        from guardian_api.product_reads import prices

        return prices(desk, symbol, start_tick, end_tick)

    @routes.get("/strategies")
    def strategy_metadata() -> dict[str, Any]:
        from guardian_api.product_reads import strategies

        return strategies(desk)

    @routes.get("/gate/decisions")
    def gate_decisions() -> dict[str, Any]:
        with desk.lock:
            return {
                "simulated": True,
                "run_id": desk.state["run_id"],
                "items": [
                    d
                    for d in desk.store.records("gate_decisions")
                    if d["run_id"] == desk.state["run_id"]
                ],
            }

    @routes.get("/portfolio")
    def portfolio() -> dict[str, Any]:
        return desk.portfolio()

    @routes.get("/collisions")
    def collisions(method: Literal["empirical", "structural", "both"] = "both") -> dict[str, Any]:
        return desk.collisions(method)

    @routes.post("/preview")
    def preview(body: Preview) -> dict[str, Any]:
        return desk.preview(body.candidate_id, body.allocation_usd)

    @routes.get("/rank")
    def rank() -> dict[str, Any]:
        with desk.lock:
            items = [desk.preview(c, 50000) for c in ("c", "d", "e")]
            items.sort(key=lambda p: (p["delta_usd"], p["candidate_id"]))
            return {"simulated": True, "items": [{**p, "rank": i + 1} for i, p in enumerate(items)]}

    @routes.get("/budget")
    def budget(multiplier: float = 2.0) -> dict[str, Any]:
        return desk.budget(multiplier)

    @routes.get("/replay")
    def replay() -> dict[str, Any]:
        return dict(desk.state)

    @routes.post("/replay/play")
    def play() -> dict[str, Any]:
        return desk.control("play")

    @routes.post("/replay/pause")
    def pause() -> dict[str, Any]:
        return desk.control("pause")

    @routes.post("/replay/seek")
    def seek(body: Seek) -> dict[str, Any]:
        if (body.tick_index is None) == (body.timestamp is None):
            raise DeskError(422, "one_seek_target_required")
        index = body.tick_index
        if body.timestamp is not None:
            try:
                target = datetime.fromisoformat(body.timestamp)
                index = next(
                    (
                        i
                        for i in range(desk.catalog.replay.clock.length)
                        if desk.catalog.tick(i).market.ts == target
                    ),
                    None,
                )
            except ValueError as exc:
                raise DeskError(422, "invalid_timestamp") from exc
            if index is None:
                raise DeskError(422, "tick_not_found")
        return desk.control("seek", index)

    @routes.post("/replay/speed")
    def speed(body: Speed) -> dict[str, Any]:
        return desk.control("speed", body.speed)

    @routes.post("/replay/reset")
    def reset(body: Reset) -> dict[str, Any]:
        return desk.control("reset", body.preset)

    @routes.get("/interventions")
    def interventions(status: str | None = None) -> dict[str, Any]:
        return {
            "simulated": True,
            "items": [
                p
                for p in desk.store.records("interventions")
                if p["run_id"] == desk.state["run_id"] and (status is None or p["status"] == status)
            ],
        }

    @routes.post("/interventions/{pid}/approve")
    def approve(pid: str, body: Decision, response: Response) -> dict[str, Any]:
        item, repeated = decide(desk, pid, True, body.note)
        response.headers["Idempotent-Replay"] = str(repeated).lower()
        return item

    @routes.post("/interventions/{pid}/reject")
    def reject(pid: str, body: Decision, response: Response) -> dict[str, Any]:
        item, repeated = decide(desk, pid, False, body.note)
        response.headers["Idempotent-Replay"] = str(repeated).lower()
        return item

    @routes.get("/orders")
    def orders() -> dict[str, Any]:
        return {
            "simulated": True,
            "items": [
                o for o in desk.store.records("orders") if o["run_id"] == desk.state["run_id"]
            ],
        }

    @routes.get("/settings")
    def settings() -> dict[str, Any]:
        return dict(desk.settings)

    @routes.put("/settings")
    def update_settings(body: UpdateSettings) -> dict[str, Any]:
        return desk.change_settings(body.model_dump())

    @routes.post("/kill")
    def kill(body: Kill) -> dict[str, Any]:
        return desk.change_settings(
            {"kill_switch": True, "kill_reason": body.reason}, "kill_switch"
        )

    @routes.post("/unkill")
    def unkill(body: Decision) -> dict[str, Any]:
        return desk.change_settings({"kill_switch": False, "kill_reason": body.note}, "kill_switch")

    @routes.get("/audit")
    def audit(limit: int = 100, after_id: int = 0, type: str | None = None) -> dict[str, Any]:
        if not 1 <= limit <= 1000 or after_id < 0:
            raise DeskError(422, "invalid_pagination")
        return {"simulated": True, "items": desk.store.audits(after_id, limit, type)}

    @routes.get("/audit/verify")
    def verify() -> dict[str, Any]:
        return desk.store.verify()

    @routes.post("/gate/tradingview/{strategy_id}")
    async def gate(strategy_id: str, request: Request, response: Response) -> dict[str, Any]:
        buffer = bytearray()
        async for chunk in request.stream():
            if len(buffer) + len(chunk) > 8192:
                raise DeskError(422, "body_too_large")
            buffer.extend(chunk)
        body = bytes(buffer)
        result, repeated = await asyncio.to_thread(
            evaluate,
            desk,
            strategy_id,
            body,
            request.headers.get("X-Guardian-Timestamp", ""),
            request.headers.get("X-Guardian-Signature", ""),
        )
        response.headers["Idempotent-Replay"] = str(repeated).lower()
        return result

    @routes.websocket("/stream")
    async def stream(ws: WebSocket) -> None:
        await ws.accept()
        try:
            after = int(ws.query_params.get("after_seq", "0"))
            if after < 0:
                await ws.close(code=1008)
                return
            events = desk.store.events(0)
            last = events[-1]["seq"] if events else 0
            if after > last:
                await ws.close(code=1008)
                return
            await ws.send_json(
                {
                    "simulated": True,
                    "seq": after if "after_seq" in ws.query_params else last,
                    "type": "hello",
                    "ts": desk.ts(),
                    "payload": desk.tick_event(),
                }
            )
            if "after_seq" not in ws.query_params:
                after = last
            heartbeat = 0
            while True:
                events = desk.store.events(after)
                if len(events) > 1000:
                    await ws.close(code=1013)
                    return
                for event in events:
                    await asyncio.wait_for(ws.send_json(event), timeout=5)
                    after = event["seq"]
                await asyncio.sleep(0.1)
                heartbeat += 1
                if heartbeat >= 150:
                    await asyncio.wait_for(
                        ws.send_json(
                            {
                                "simulated": True,
                                "type": "ping",
                                "seq": after,
                                "ts": desk.ts(),
                                "payload": {},
                            }
                        ),
                        timeout=5,
                    )
                    heartbeat = 0
        except (WebSocketDisconnect, RuntimeError, TimeoutError, ValueError):
            return

    return routes
