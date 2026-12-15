"""Advisory MANUAL candidate orchestration over existing risk functions only."""

from decimal import ROUND_DOWN, Decimal
from typing import Any

from guardian_api.contracts import Preflight
from guardian_api.desk import Desk
from guardian_risk.models import Instrument, InstrumentKind, Position
from guardian_risk.preview import preview_candidate
from guardian_risk.snapshot import RiskSnapshot, snapshot


def usage(result: RiskSnapshot) -> list[dict[str, Any]]:
    """Expose existing budget attribution without recalculating it."""
    return [
        {
            "strategy_id": u.strategy_id,
            "used_usd": u.used,
            "limit_usd": u.budget,
            "utilisation": u.utilization,
        }
        for u in result.usage
    ]


def preflight(desk: Desk, request: Preflight) -> dict[str, Any]:
    """Add to MANUAL; try the Gate's fixed fractions, never write state or forward."""
    with desk.lock:
        tick = desk.catalog.risk_tick(desk.state["tick_index"])
        base = tick.snapshot
        result: dict[str, Any] = {
            "simulated": True,
            "advisory": True,
            "forwarded": False,
            "run_id": desk.state["run_id"],
            "tick_index": tick.index,
            "ts": tick.market.ts.isoformat(),
            "symbol": request.symbol,
            "side": request.side,
            "requested_size": float(request.size),
            "verdict": "blocked",
            "reason_code": "unsupported_instrument",
            "es_before": base.report.es95,
            "es_after": None,
            "delta_usd": None,
            "percent": None,
            "pct_suppressed": base.report.es95 < desk.config.pct_min_base,
            "largest_fitting_size": 0.0,
            "overlap": [],
            "limit_usage_before": usage(base),
            "limit_usage_after": None,
            "ladder_before": base.ladder.level.value,
            "ladder_after": None,
            "coverage_valid": base.report.coverage_valid,
            "confidence": base.report.confidence,
            "empirical_note": "No observed history for a new order; empirical overlap unavailable",
        }
        if desk.settings["kill_switch"]:
            result["reason_code"] = "kill_switch"
            return result
        if not base.report.coverage_valid:
            result["reason_code"] = "insufficient_stress_coverage"
            return result
        if base.report.confidence != "high":
            result["reason_code"] = "low_confidence"
            return result
        instruments = {p.instrument.symbol: p.instrument for p in tick.book}
        instruments.update(
            {
                u + "-PERP": Instrument(symbol=u + "-PERP", underlying=u, kind=InstrumentKind.PERP)
                for u in tick.market.spot
            }
        )
        instrument = instruments.get(request.symbol)
        if instrument is None:
            return result
        if instrument.expiry is not None and instrument.expiry <= tick.market.ts:
            result["reason_code"] = "expired_instrument"
            return result
        step = (
            desk.config.perp_lot_step
            if instrument.kind == InstrumentKind.PERP
            else desk.config.option_lot_step
        )
        quantity = (request.size / step).to_integral_value(rounding=ROUND_DOWN) * step
        result["evaluated_size"] = float(quantity)
        if quantity <= 0:
            result["reason_code"] = "below_lot_step"
            return result
        sign = 1 if request.side == "buy" else -1
        full: RiskSnapshot | None = None
        for fraction in (
            Decimal("1"),
            Decimal(".75"),
            Decimal(".5"),
            Decimal(".25"),
            Decimal(".1"),
        ):
            size = (quantity * fraction / step).to_integral_value(rounding=ROUND_DOWN) * step
            if size <= 0:
                continue
            candidate = Position(
                strategy_id="MANUAL", instrument=instrument, size=float(size) * sign, avg_price=0
            )
            evaluated = snapshot(
                [*tick.book, candidate],
                tick.market,
                desk.catalog.replay.seed,
                scenarios=base.context.scenarios,
                total_budget=base.budget,
            )
            if full is None:
                full = evaluated
                result.update(
                    es_after=full.report.es95,
                    delta_usd=full.report.es95 - base.report.es95,
                    limit_usage_after=usage(full),
                    ladder_after=full.ladder.level.value,
                )
                if not result["pct_suppressed"] and base.report.es95 > 0:
                    result["percent"] = (full.report.es95 - base.report.es95) / base.report.es95
                isolated = candidate.model_copy(update={"strategy_id": "PREFLIGHT"})
                overlap = preview_candidate(
                    tick.book, [isolated], tick.market, candidate_id="PREFLIGHT", base=base.context
                )
                result["overlap"] = [
                    {
                        "simulated": True,
                        "strategy_id": p.b if p.a == "PREFLIGHT" else p.a,
                        "structural": p.model_dump(mode="json"),
                        "empirical": None,
                        "n_unit": "days",
                        "n_calm": None,
                        "n_normal": None,
                        "n_stress": None,
                    }
                    for p in overlap.collisions
                ]
                if not full.report.coverage_valid or full.report.confidence != "high":
                    result["reason_code"] = (
                        "insufficient_stress_coverage"
                        if not full.report.coverage_valid
                        else "low_confidence"
                    )
                    return result
            manual = next(u for u in evaluated.usage if u.strategy_id == "MANUAL")
            if (
                evaluated.report.coverage_valid
                and evaluated.report.confidence == "high"
                and manual.utilization <= 1
                and evaluated.ladder.utilization <= 1
            ):
                result["largest_fitting_size"] = float(size)
                break
        result["verdict"] = (
            "fits" if result["largest_fitting_size"] == float(quantity) else "too_big"
        )
        result["reason_code"] = "within_limits" if result["verdict"] == "fits" else "no_headroom"
        return result
