"""Canonical SIMULATED final-P2 checkpoint. All valuations use guardian_risk."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from guardian_risk.ledger import exposure_vectors
from guardian_risk.models import Side
from guardian_sim.market import list_presets
from guardian_sim.replay import Replay


def checkpoint(replay: Replay) -> dict[str, Any]:
    """Build computed empirical, structural, candidate and diagnostic evidence."""
    replay.finish()
    ticks: list[dict[str, Any]] = [
        {
            "simulated": True,
            "index": t.index,
            "ts": t.market.ts.isoformat(),
            "es95": t.snapshot.report.es95,
            "level": t.snapshot.ladder.level.value,
            "coverage_valid": t.snapshot.report.coverage_valid,
            "elapsed_ms": t.elapsed_ms,
            "gross_base_notional": sum(
                abs(p.size) * p.instrument.multiplier * t.market.spot[p.instrument.underlying]
                for p in t.book
            ),
        }
        for t in replay.ticks
    ]
    transitions = [t for i, t in enumerate(ticks) if i == 0 or t["level"] != ticks[i - 1]["level"]]
    losses = [
        -sum(replay.daily.pnl[s][i] for s in ("A", "B", "MANUAL")) for i in range(len(replay.path))
    ]
    peak_day = int(np.argmax(losses))
    peak_close = datetime.combine(replay.path.dates[peak_day] + timedelta(days=1), time(), UTC)
    lead: dict[str, Any] = {
        "simulated": True,
        "peak_loss_day": replay.path.dates[peak_day].isoformat(),
        "peak_loss_close": peak_close.isoformat(),
    }
    for level in ("amber", "red"):
        first = next((t for t in ticks if t["level"] == level), None)
        lead[level] = (
            None
            if first is None
            else {
                "ts": first["ts"],
                "hours_before_peak_close": (
                    peak_close - datetime.fromisoformat(first["ts"])
                ).total_seconds()
                / 3600,
            }
        )
    peak = replay.peak_exposure_tick
    collision = replay.collision.model_dump(mode="json")
    structural = replay.structural.model_dump(mode="json")
    for pair in structural["pairs"]:
        for key in ("n_calm", "n_normal", "n_stress"):
            pair.pop(key)
        pair["n_observed_days"] = None
    history = replay._warm.regimes + replay.path.regimes[: peak.index // 4]
    rank_points = {}
    for name, tick in (("peak", peak), ("spike", replay.spike_tick)):
        ranked = replay.previews(tick)
        e = exposure_vectors(tick.candidates["E"], tick.market)[0]
        rank_points[name] = {
            "simulated": True,
            "ts": tick.market.ts.isoformat(),
            "base_es95": tick.snapshot.report.es95,
            "ranked": [p.model_dump(mode="json") for p in ranked],
            "E_theta_per_day": sum(x.theta for x in e.by_underlying.values()),
            "E_open_premium": sum(
                p.size * p.avg_price * p.instrument.multiplier for p in tick.candidates["E"]
            ),
        }
    iv_distribution = {}
    for regime in ("calm", "normal", "stress"):
        mask = np.array([r == regime for r in replay.path.regimes])
        iv_distribution[regime] = {
            u: dict(
                zip(
                    ("min", "median", "max"),
                    [float(x) for x in np.quantile(replay.path.atm_iv[u][mask], [0, 0.5, 1])],
                    strict=True,
                )
            )
            if mask.any()
            else None
            for u in ("BTC", "ETH")
        }
    elapsed = [t.elapsed_ms for t in replay.ticks]
    return {
        "simulated": True,
        "preset": replay.path.preset.name,
        "seed": replay.seed,
        "k": replay.k,
        "n_scenarios": replay.ticks[0].snapshot.n_scenarios,
        "budget": replay.budget,
        "budget_rule": "twice initial ES; unchanged",
        "ticks": ticks,
        "transitions": transitions,
        "lead_time": lead,
        "warnings": replay.warnings,
        "regime_baseline": "EWMA half-life 1d; prior-30d rolling median; 14d warm-up",
        "regime_shares": {
            r: sum(x == r for x in replay.path.regimes) / len(replay.path)
            for r in ("calm", "normal", "stress")
        },
        "iv_units": "annualized fraction",
        "iv_distribution": iv_distribution,
        "probe_comparison": "Dec8 numeric IV range unavailable; unverified",
        "collision": collision,
        "empirical_n_unit": "complete active-overlap days",
        "collision_headlines": [p for p in collision["pairs"] if not p["low_confidence"]],
        "structural": {
            "simulated": True,
            "label": "structural",
            "observed_n_days": None,
            "horizon_days": peak.snapshot.horizon_days,
            "source_history_days": {
                r: sum(x == r for x in history) for r in ("calm", "normal", "stress")
            },
            "pairs": structural["pairs"],
        },
        "peak_exposure": {
            "simulated": True,
            "ts": peak.market.ts.isoformat(),
            "es95": peak.snapshot.report.es95,
        },
        "previews": rank_points["peak"]["ranked"],
        "ranking_points": rank_points,
        "E_total_premium_paid": sum(
            f.size * f.price * f.instrument.multiplier
            for f in replay.account.fills
            if f.strategy_id == "E" and f.side == Side.BUY
        ),
        "D_label": (
            "path-dependent; static scenario engine cannot represent "
            "trend-following convexity; not a hedge"
        ),
        "timings": {
            "simulated": True,
            "mean_ms": float(np.mean(elapsed)),
            "p95_ms": float(np.quantile(elapsed, 0.95)),
            "max_ms": max(elapsed),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preset", choices=list_presets(), default="calm_to_spike")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--k", type=int, default=3000)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    result = checkpoint(Replay(args.preset, args.seed, args.k))
    text = json.dumps(result, indent=2, allow_nan=False)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text + "\n")
    print("SIMULATED final P2 checkpoint")
    print(text)


if __name__ == "__main__":
    main()
