"""JSON-only persisted read records. Risk contexts are rebuilt only on demand."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from guardian_api.store import canonical
from guardian_risk.budgets import StrategyBudget
from guardian_risk.ladder import LadderDecision
from guardian_risk.models import LadderLevel, MarketState, Position, RiskReport


@dataclass(frozen=True)
class SnapshotRecord:
    report: RiskReport
    ladder: LadderDecision
    usage: tuple[StrategyBudget, ...]
    budget: float
    n_scenarios: int


@dataclass(frozen=True)
class TickRecord:
    index: int
    market: MarketState
    book: tuple[Position, ...]
    snapshot: SnapshotRecord
    simulated: bool = True


def encode(tick: Any) -> dict[str, Any]:
    return {
        "simulated": True,
        "index": tick.index,
        "market": tick.market.model_dump(mode="json"),
        "book": [p.model_dump(mode="json") for p in tick.book],
        "snapshot": {
            "report": tick.snapshot.report.model_dump(mode="json"),
            "ladder": asdict(tick.snapshot.ladder),
            "usage": [asdict(u) for u in tick.snapshot.usage],
            "budget": tick.snapshot.budget,
            "n_scenarios": tick.snapshot.n_scenarios,
        },
    }


def decode(data: dict[str, Any]) -> TickRecord:
    snap = data["snapshot"]
    ladder = dict(snap["ladder"])
    ladder["level"] = LadderLevel(ladder["level"])
    ladder["targets"] = tuple(ladder["targets"])
    ladder["usage"] = tuple(StrategyBudget(**u) for u in ladder["usage"])
    return TickRecord(
        data["index"],
        MarketState.model_validate(data["market"]),
        tuple(Position.model_validate(p) for p in data["book"]),
        SnapshotRecord(
            RiskReport.model_validate(snap["report"]),
            LadderDecision(**ladder),
            tuple(StrategyBudget(**u) for u in snap["usage"]),
            snap["budget"],
            snap["n_scenarios"],
        ),
    )


def save(path: Path, payload: dict[str, Any]) -> None:
    body = canonical(payload)
    envelope = canonical({"sha256": hashlib.sha256(body.encode()).hexdigest(), "payload": payload})
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(envelope)
    temp.replace(path)


def load(path: Path) -> dict[str, Any]:
    try:
        envelope = json.loads(path.read_text())
        payload: dict[str, Any] = envelope["payload"]
        if hashlib.sha256(canonical(payload).encode()).hexdigest() != envelope["sha256"]:
            raise ValueError("cache checksum mismatch")
        return payload
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid replay cache") from exc
