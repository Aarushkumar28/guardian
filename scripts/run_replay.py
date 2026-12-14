"""Headless SIMULATED replay; no external services or order execution."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np

from guardian_sim.market import list_presets
from guardian_sim.replay import Replay


def checkpoint(replay: Replay) -> dict[str, Any]:
    """Serialize computed results, retaining simulated provenance."""
    replay.finish()
    ticks = []
    transitions = []
    previous = None
    for tick in replay.ticks:
        level = tick.snapshot.ladder.level.value
        row = {
            "simulated": True,
            "index": tick.index,
            "ts": tick.market.ts.isoformat(),
            "es95": tick.snapshot.report.es95,
            "level": level,
            "elapsed_ms": tick.elapsed_ms,
        }
        positions = list(tick.book) + [p for ps in tick.candidates.values() for p in ps]
        row["exposure"] = {
            strategy: {
                "simulated": True,
                "positions": sum((p.strategy_id or "MANUAL") == strategy for p in positions),
                "gross_underlying_notional": sum(
                    abs(p.size)
                    * p.instrument.multiplier
                    * tick.market.spot[p.instrument.underlying]
                    for p in positions
                    if (p.strategy_id or "MANUAL") == strategy
                ),
            }
            for strategy in ("A", "B", "C", "D", "MANUAL")
        }
        row["coverage_valid"] = tick.snapshot.report.coverage_valid
        row["coverage_note"] = tick.snapshot.report.coverage_note
        ticks.append(row)
        if level != previous:
            transitions.append(row)
            previous = level
    returns = []
    for regime in ("calm", "normal", "stress"):
        mask = np.array([r == regime for r in replay.path.regimes])
        count = int(mask.sum())
        rho = (
            float(
                np.corrcoef(replay.path.returns["BTC"][mask], replay.path.returns["ETH"][mask])[
                    0, 1
                ]
            )
            if count >= 3
            else None
        )
        returns.append({"simulated": True, "regime": regime, "days": count, "rho": rho})
    elapsed = np.array([t.elapsed_ms for t in replay.ticks])
    started = perf_counter()
    collision = replay.collision
    collision_ms = (perf_counter() - started) * 1000
    peak = replay.peak_exposure_tick
    previews = replay.previews()
    shock_comparison = [
        {
            "simulated": True,
            "candidate": p.candidate_id,
            "day": shock.day.isoformat(),
            "loss_without": shock.loss_without,
            "loss_with": shock.loss_with,
            "delta_dollars": shock.loss_with - shock.loss_without,
            "delta_pct": (shock.loss_with - shock.loss_without) / shock.loss_without
            if shock.loss_without != 0
            else None,
        }
        for p in previews
        for shock in p.shock_replay
    ]
    return {
        "simulated": True,
        "preset": replay.path.preset.name,
        "seed": replay.seed,
        "k": replay.k,
        "n_scenarios": replay.ticks[0].snapshot.n_scenarios,
        "budget": replay.budget,
        "ticks": ticks,
        "transitions": transitions,
        "returns": returns,
        "collision": collision.model_dump(mode="json"),
        "collision_headlines": [
            p.model_dump(mode="json") for p in collision.pairs if not p.low_confidence
        ],
        "regime_shares": {
            r: sum(x == r for x in replay.path.regimes) / len(replay.path)
            for r in ("calm", "normal", "stress")
        },
        "regime_baseline": "fixed initial annual volatility; not rolling",
        "stress_episodes": sum(
            r == "stress" and (i == 0 or replay.path.regimes[i - 1] != "stress")
            for i, r in enumerate(replay.path.regimes)
        ),
        "peak_exposure": {
            "simulated": True,
            "index": peak.index,
            "ts": peak.market.ts.isoformat(),
            "es95": peak.snapshot.report.es95,
            "gross_underlying_notional": sum(
                abs(p.size) * p.instrument.multiplier * peak.market.spot[p.instrument.underlying]
                for p in peak.book
            ),
        },
        "shock_comparison": shock_comparison,
        "previews": [p.model_dump(mode="json") for p in previews],
        "daily": {
            "simulated": True,
            "dates": [d.isoformat() for d in replay.daily.dates],
            "regimes": [r.value for r in replay.daily.regimes],
            "pnl": replay.daily.pnl,
        },
        "timings": {
            "simulated": True,
            "collision_ms": collision_ms,
            "mean_ms": float(elapsed.mean()),
            "p95_ms": float(np.quantile(elapsed, 0.95)),
            "max_ms": float(elapsed.max()),
        },
        "cache": {"simulated": True, "hits": replay.cache.hits, "misses": replay.cache.misses},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preset", choices=list_presets(), default="calm_to_spike")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--k", type=int, default=3000)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    replay = Replay(args.preset, args.seed, args.k)
    print(
        f"SIMULATED {args.preset} seed={args.seed} K_per_source={args.k} "
        f"total_scenarios={replay.at(0).snapshot.n_scenarios}"
    )
    for index in range(replay.clock.length):
        tick = replay.at(index)
        print(
            f"SIMULATED {tick.market.ts.isoformat()} ES95={tick.snapshot.report.es95:.2f} "
            f"{tick.snapshot.ladder.level.value.upper()} {tick.elapsed_ms:.2f}ms"
        )
    report = checkpoint(replay)
    print("SIMULATED diagnostic collision table (low-confidence pairs excluded from headlines)")
    for pair in report["collision"]["pairs"]:
        label = "LOW CONFIDENCE" if pair["low_confidence"] else "eligible"
        print(
            f"SIMULATED {pair['a']}/{pair['b']} {label} "
            f"n={pair['n_calm']}/{pair['n_normal']}/{pair['n_stress']} "
            f"calm={pair['rho_calm']:+.6f} CI={pair['rho_calm_ci']} "
            f"stress={pair['rho_stress']:+.6f} CI={pair['rho_stress_ci']} "
            f"jump={pair['jump']:+.6f} CI={pair['jump_ci']}"
        )
    for section in (
        "returns",
        "regime_shares",
        "regime_baseline",
        "stress_episodes",
        "transitions",
        "peak_exposure",
        "previews",
        "shock_comparison",
        "timings",
        "cache",
    ):
        print(f"SIMULATED {section}: {json.dumps(report[section])}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
