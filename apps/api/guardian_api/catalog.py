"""Frozen replay adapter. Existing risk/sim code supplies every financial number."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from guardian_api.tick_cache import TickRecord, decode, encode, load, save
from guardian_risk.ledger import exposure_vectors
from guardian_risk.preview import preview_candidate
from guardian_sim.replay import Replay, ReplayTick


class Catalog:
    def __init__(
        self,
        preset: str = "calm_to_spike",
        seed: int = 42,
        k: int = 3000,
        artifact_path: Path | None = None,
    ) -> None:
        self.source_commit = "3239da22f19574ca3797b07f653a162bb10e5aae"
        self.expected: dict[str, Any] | None = None
        if artifact_path is not None:
            raw = artifact_path.read_bytes()
            self.expected = json.loads(raw)
            if self.expected["simulated"] is not True:
                raise ValueError("artifact must be simulated")
            preset, seed, k = self.expected["preset"], self.expected["seed"], self.expected["k"]
            self.digest = hashlib.sha256(self.source_commit.encode() + raw).hexdigest()
        else:
            self.digest = hashlib.sha256(f"p2-complete:{preset}:{seed}:{k}".encode()).hexdigest()
        self.replay = Replay(preset, seed, k)
        self.records: dict[int, TickRecord] = {}
        self.cached_warnings: list[dict[str, Any]] = []
        self.cache_directory: Path | None = None

    def prepare(self, directory: Path) -> None:
        """Warm every read tick once, or load checked JSON records without repricing."""
        self.cache_directory = directory
        path = directory / f"v1-{self.digest}.json"
        if path.exists():
            payload = load(path)
            if (
                payload["digest"] != self.digest
                or len(payload["ticks"]) != self.replay.clock.length
            ):
                raise ValueError("replay cache source mismatch")
            for index, data in enumerate(payload["ticks"]):
                tick = decode(data)
                if tick.index != index:
                    raise ValueError("replay cache index mismatch")
                self._verify(tick)
                self.records[index] = tick
            self.cached_warnings = payload["warnings"]
            return
        for index in range(self.replay.clock.length):
            self.tick(index)
            if index % 40 == 0:
                logging.getLogger(__name__).info(
                    "simulated replay cache %s: %s/%s", self.digest, index, self.replay.clock.length
                )
        save(
            path,
            {
                "simulated": True,
                "digest": self.digest,
                "ticks": [encode(t) for t in self.replay.ticks],
                "warnings": self.replay.warnings,
            },
        )

    def _verify(self, tick: Any) -> None:
        if self.expected is not None:
            expected = self.expected["ticks"][tick.index]
            if (
                tick.snapshot.report.es95 != expected["es95"]
                or tick.snapshot.ladder.level.value != expected["level"]
            ):
                raise ValueError("derived replay does not match frozen artifact")

    def risk_tick(self, index: int) -> ReplayTick:
        tick = self.replay.at(index)
        self._verify(tick)
        return tick

    def tick(self, index: int) -> ReplayTick | TickRecord:
        tick = self.records.get(index)
        if tick is not None:
            return tick
        return self.risk_tick(index)

    def preview(self, index: int, candidate: str) -> dict[str, Any]:
        tick = self.risk_tick(index)
        key = candidate.upper()
        if key not in tick.candidates:
            raise ValueError("candidate_unsupported")
        result = preview_candidate(
            tick.book,
            tick.candidates[key],
            tick.market,
            candidate_id=key,
            allocation=50_000,
            base=tick.snapshot.context,
        )
        data = result.model_dump(mode="json")
        self.replay.finish()
        retrospective = next(p for p in self.replay.previews(tick) if p.candidate_id == key)
        data["shock_replay"] = [x.model_dump(mode="json") for x in retrospective.shock_replay]
        data["model_limitation"] = key == "D"
        data["model_limitation_note"] = (
            "Static scenario engine cannot represent trend-following convexity"
            if key == "D"
            else ""
        )
        # Same open-premium and daily-theta data extraction as guardian_sim.report.
        data["premium_paid_usd"] = None
        data["theta_per_day_usd"] = None
        data["costs_as_of"] = tick.market.ts.isoformat()
        data["costs_note"] = "Current open position premium and daily theta; not lifetime cost"
        if key == "E":
            data["premium_paid_usd"] = sum(
                p.size * p.avg_price * p.instrument.multiplier for p in tick.candidates["E"]
            )
            exposure = exposure_vectors(tick.candidates["E"], tick.market)[0]
            data["theta_per_day_usd"] = sum(x.theta for x in exposure.by_underlying.values())
        data["delta_usd"] = data["marginal"]
        return data
