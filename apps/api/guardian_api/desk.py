"""Replay/application orchestration. No exchange access or new risk formulas."""

from __future__ import annotations

import hashlib
import sqlite3
from threading import RLock
from typing import Any
from uuid import uuid4

from guardian_api.catalog import Catalog
from guardian_api.readmodels import lead_times
from guardian_api.settings import Settings
from guardian_api.store import Store
from guardian_risk.budgets import build_budgets
from guardian_risk.ladder import ladder_level


class DeskError(Exception):
    def __init__(self, status: int, code: str) -> None:
        self.status, self.code = status, code
        super().__init__(code)


class Desk:
    def __init__(self, store: Store, catalog: Catalog, settings: Settings) -> None:
        self.store, self.catalog, self.config = store, catalog, settings
        self.lock = RLock()
        self.state = store.get("runs", "current") or self.new_run()
        if self.state["preset"] != self.catalog.replay.path.preset.name:
            self.catalog = Catalog(
                self.state["preset"],
                self.state.get("seed", catalog.replay.seed),
                self.state.get("k", catalog.replay.k),
            )
        if self.state["artifact_digest"] != self.catalog.digest:
            raise ValueError("persisted run source does not match replay catalog")
        self.settings = store.get("settings_state", "current") or {
            "simulated": True,
            "kill_switch": False,
            "enforcement_mode": settings.enforcement,
            "preauth_max_reduction_pct": 20,
            "paused_entries": [],
        }
        self.store.put("runs", "current", self.state)
        self.store.put("settings_state", "current", self.settings)

    def new_run(self) -> dict[str, Any]:
        return {
            "simulated": True,
            "run_id": str(uuid4()),
            "preset": self.catalog.replay.path.preset.name,
            "seed": self.catalog.replay.seed,
            "k": self.catalog.replay.k,
            "tick_index": 0,
            "status": "paused",
            "speed": 1.0,
            "artifact_digest": self.catalog.digest,
        }

    def tick(self) -> Any:
        try:
            return self.catalog.tick(self.state["tick_index"])
        except ValueError as exc:
            raise DeskError(503, "replay_unavailable") from exc

    def ts(self) -> str:
        return str(self.tick().market.ts.isoformat())

    def emit(
        self, conn: sqlite3.Connection, kind: str, payload: dict[str, Any], actor: str = "system"
    ) -> None:
        row = self.store.audit(
            self.ts(), kind, actor, kind, payload, self.state["tick_index"], connection=conn
        )
        self.store.event(self.ts(), "audit", row, connection=conn)
        self.store.event(self.ts(), kind, payload, connection=conn)

    def control(self, action: str, value: Any = None) -> dict[str, Any]:
        with self.lock:
            prior_state, prior_settings, prior_catalog = (
                dict(self.state),
                dict(self.settings),
                self.catalog,
            )
            if action == "seek":
                index = int(value)
                if not 0 <= index < self.catalog.replay.clock.length:
                    raise DeskError(422, "tick_out_of_range")
                self.catalog.tick(index)
                self.state["tick_index"] = index
            elif action == "speed":
                self.state["speed"] = float(value)
            elif action in ("play", "pause"):
                self.state["status"] = "playing" if action == "play" else "paused"
            elif action == "reset":
                source = Catalog(str(value), self.catalog.replay.seed, self.catalog.replay.k)
                if self.catalog.cache_directory is not None:
                    source.prepare(self.catalog.cache_directory)
                self.catalog = source
                self.state = self.new_run()
                self.settings = {**self.settings, "paused_entries": []}

            def commit(conn: sqlite3.Connection) -> None:
                self.store.put("runs", "current", self.state, connection=conn)
                if action == "reset":
                    self.store.put("settings_state", "current", self.settings, connection=conn)
                self.emit(conn, "replay_control", {"action": action, **self.state}, "user")
                if action in ("seek", "reset"):
                    from guardian_api.controller import propose

                    propose(self, conn)
                    self.store.event(self.ts(), "tick", self.tick_event(), connection=conn)

            try:
                self.store.write(commit)
            except BaseException:
                self.state, self.settings, self.catalog = prior_state, prior_settings, prior_catalog
                raise
            if self.settings["enforcement_mode"] == "auto" and self.config.allow_auto:
                from guardian_api.controller import decide

                for proposal in self.store.records("interventions"):
                    if (
                        proposal["run_id"] == self.state["run_id"]
                        and proposal["status"] == "proposed"
                        and proposal["tick_index"] == self.state["tick_index"]
                        and proposal["kind"] == "scale"
                        and proposal["facts"]["coverage_valid"]
                        and (1 - float(proposal["facts"]["scale"])) * 100
                        <= self.settings["preauth_max_reduction_pct"]
                    ):
                        try:
                            decide(
                                self,
                                proposal["id"],
                                True,
                                "pre-authorized reduction",
                                actor="system",
                            )
                        except DeskError as exc:
                            self.error(exc.code)
            return dict(self.state)

    def tick_event(self) -> dict[str, Any]:
        with self.lock:
            return self._tick_event()

    def _tick_event(self) -> dict[str, Any]:
        tick = self.tick()
        return {
            **self.state,
            "timestamp": self.ts(),
            "es95": tick.snapshot.report.es95,
            "ladder_level": tick.snapshot.ladder.level.value,
        }

    def advance(self) -> None:
        with self.lock:
            if self.state["status"] != "playing":
                return
            if self.state["tick_index"] + 1 >= self.catalog.replay.clock.length:
                self.state["status"] = "paused"
                self.store.put("runs", "current", self.state)
                return
            self.control("seek", self.state["tick_index"] + 1)

    def portfolio(self) -> dict[str, Any]:
        with self.lock:
            return self._portfolio()

    def _portfolio(self) -> dict[str, Any]:
        tick = self.tick()
        strategies = []
        for usage in tick.snapshot.usage:
            legs = [p for p in tick.book if (p.strategy_id or "MANUAL") == usage.strategy_id]
            strategies.append(
                {
                    "simulated": True,
                    "id": usage.strategy_id,
                    "label": usage.strategy_id,
                    "is_manual": usage.strategy_id == "MANUAL",
                    "allocation": None,
                    "allocation_note": "risk budget uses equal unit weights; capital unspecified",
                    "level": ladder_level(usage.utilization).value,
                    "budget": usage.budget,
                    "used": usage.used,
                    "utilisation": usage.utilization,
                    "position_count": len(legs),
                    "gross_notional": sum(
                        abs(p.size)
                        * p.instrument.multiplier
                        * tick.market.spot[p.instrument.underlying]
                        for p in legs
                    ),
                }
            )
        return {
            "simulated": True,
            "run_id": self.state["run_id"],
            "tick_index": tick.index,
            "ts": self.ts(),
            "book": {
                **tick.snapshot.report.model_dump(mode="json"),
                "k": tick.snapshot.n_scenarios,
                "warnings": [
                    w
                    for w in (self.catalog.cached_warnings or self.catalog.replay.warnings)
                    if w["index"] == tick.index
                ],
            },
            "positions": [p.model_dump(mode="json") for p in tick.book],
            "strategies": strategies,
            "ladder_level": tick.snapshot.ladder.level.value,
            "source": "api_derived",
            "artifact_digest": self.catalog.digest,
        }

    def preview(self, candidate: str, allocation: float) -> dict[str, Any]:
        with self.lock:
            return self._preview(candidate, allocation)

    def _preview(self, candidate: str, allocation: float) -> dict[str, Any]:
        if allocation != 50000:
            raise DeskError(422, "allocation_unsupported")
        result = self.catalog.preview(self.state["tick_index"], candidate)
        result["pct_suppressed"] = result["es_before"] < self.config.pct_min_base
        if result["pct_suppressed"]:
            result["delta_pct"] = None
        return result

    def collisions(self, method: str) -> dict[str, Any]:
        with self.lock:
            return self._collisions(method)

    def _collisions(self, method: str) -> dict[str, Any]:
        self.catalog.replay.finish()
        result: dict[str, Any] = {"simulated": True}
        if method in ("empirical", "both"):
            pairs = self.catalog.replay.collision.model_dump(mode="json")["pairs"]
            result["empirical"] = [
                {
                    **p,
                    "method": "empirical",
                    "n_unit": "days",
                    "headline_eligible": not p["low_confidence"],
                }
                for p in pairs
            ]
        if method in ("structural", "both"):
            pairs = self.catalog.replay.structural.model_dump(mode="json")["pairs"]
            history = (
                self.catalog.replay._warm.regimes
                + self.catalog.replay.path.regimes[
                    : self.catalog.replay.peak_exposure_tick.index // 4
                ]
            )
            result["source_history_days"] = {
                r: sum(x == r for x in history) for r in ("calm", "normal", "stress")
            }
            result["structural_as_of"] = (
                self.catalog.replay.peak_exposure_tick.market.ts.isoformat()
            )
            result["structural"] = [
                {
                    **p,
                    "method": "structural",
                    "n_calm": None,
                    "n_normal": None,
                    "n_stress": None,
                    "n_unit": "observed days not applicable",
                    "rho_calm_ci": None,
                    "rho_stress_ci": None,
                    "jump_ci": None,
                    "low_confidence": None,
                    "headline_eligible": False,
                }
                for p in pairs
            ]
        return result

    def budget(self, multiplier: float) -> dict[str, Any]:
        with self.lock:
            return self._budget(multiplier)

    def _budget(self, multiplier: float) -> dict[str, Any]:
        if multiplier not in (1.0, 1.25, 1.5, 2.0):
            raise DeskError(422, "multiplier_unsupported")
        tick = self.catalog.risk_tick(self.state["tick_index"])
        limit = self.catalog.tick(0).snapshot.report.es95 * multiplier
        result = build_budgets(tick.snapshot.context.pnl, None, limit)
        return {
            "simulated": True,
            "multiplier": multiplier,
            "total_budget": limit,
            "strategies": [
                {
                    "id": s.strategy_id,
                    "budget": s.budget,
                    "used": s.used,
                    "utilisation": s.utilization,
                }
                for s in result.strategies
            ],
            "lead_time": lead_times(self.catalog.replay, multiplier),
            "lead_time_note": "api_derived using existing ladder bands; frozen stream unchanged",
        }

    def change_settings(self, values: dict[str, Any], kind: str = "settings") -> dict[str, Any]:
        with self.lock:
            if values.get("enforcement_mode") == "auto" and not self.config.allow_auto:
                raise DeskError(422, "auto_not_authorized")
            new = {**self.settings, **values}

            def commit(conn: sqlite3.Connection) -> None:
                self.store.put("settings_state", "current", new, connection=conn)
                self.emit(conn, kind, new, "user")

            self.store.write(commit)
            self.settings = new
            return dict(new)

    def error(self, code: str) -> None:
        with self.lock:
            self.store.write(lambda conn: self.emit(conn, "error", {"code": code}, "user"))


def identifier(*values: object) -> str:
    return hashlib.sha256(":".join(str(v) for v in values).encode()).hexdigest()
