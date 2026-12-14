"""Derived reporting adapters; risk bands are evaluated by the frozen risk code."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any

from guardian_risk.ladder import ladder_level
from guardian_sim.replay import Replay


def lead_times(replay: Replay, multiplier: float) -> list[dict[str, Any]]:
    """Signed hours from first exact ladder state to each episode's loss-close."""
    replay.finish()
    budget = replay.ticks[0].snapshot.report.es95 * multiplier
    previous = None
    changed = 0
    levels = []
    for tick in replay.ticks:
        level = ladder_level(
            tick.snapshot.report.es95 / budget,
            previous,
            min_dwell_ticks=4,
            ticks_in_level=tick.index - changed,
        )
        if level != previous:
            changed = tick.index
        levels.append(level.value)
        previous = level
    length = 50 if replay.path.preset.name == "long_run" else len(replay.path)
    rows = []
    for start in range(0, len(replay.path), length):
        end = min(start + length, len(replay.path))
        losses = [
            -sum(replay.daily.pnl[s][i] for s in ("A", "B", "MANUAL")) for i in range(start, end)
        ]
        peak = start + max(range(len(losses)), key=lambda i: losses[i])
        close = datetime.combine(replay.path.dates[peak] + timedelta(days=1), time(), UTC)
        row: dict[str, Any] = {
            "simulated": True,
            "episode_start": replay.path.dates[start].isoformat(),
            "peak_loss_day": replay.path.dates[peak].isoformat(),
            "multiplier": multiplier,
        }
        for band in ("amber", "red"):
            first = next((i for i in range(start * 4, end * 4) if levels[i] == band), None)
            row[band] = (
                None
                if first is None
                else {
                    "ts": replay.ticks[first].market.ts.isoformat(),
                    "hours_before_peak_close": (
                        close - replay.ticks[first].market.ts
                    ).total_seconds()
                    / 3600,
                }
            )
        rows.append(row)
    return rows
