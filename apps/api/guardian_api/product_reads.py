"""Read-only product adapters over the frozen replay and persisted decisions."""

from typing import Any

from guardian_api.desk import Desk, DeskError
from guardian_sim.market import market_state


def prices(desk: Desk, symbol: str, start_tick: int, end_tick: int | None) -> dict[str, Any]:
    """Return captured six-hour samples; no OHLC or finer price path is inferred."""
    with desk.lock:
        path = desk.catalog.replay.path
        if symbol not in ("BTC-PERP", "ETH-PERP"):
            raise DeskError(422, "unsupported_instrument")
        end = desk.state["tick_index"] if end_tick is None else end_tick
        if not 0 <= start_tick <= end < desk.catalog.replay.clock.length:
            raise DeskError(422, "invalid_price_range")
        items = []
        for index in range(start_tick, end + 1):
            day, quarter = divmod(index, 4)
            market = market_state(path, day, (quarter + 1) / 4)
            items.append(
                {
                    "simulated": True,
                    "tick_index": index,
                    "ts": market.ts.isoformat(),
                    "price": market.spot[symbol.removesuffix("-PERP")],
                    "daily_point": quarter == 3,
                }
            )
        return {
            "simulated": True,
            "run_id": desk.state["run_id"],
            "symbol": symbol,
            "step_hours": 6,
            "series_kind": "line",
            "caption": "Model-generated prices, 6-hour samples, interpolated between daily values",
            "items": items,
        }


def strategies(desk: Desk) -> dict[str, Any]:
    """Demo configuration describes strategies without claiming exchange attribution."""
    labels = (
        ("A", "BTC daily strangle", "Marketplace", "BTC", "Short BTC options; rolls daily."),
        ("B", "ETH weekend strangle", "Trading Bot", "ETH", "Short ETH options on weekends."),
        ("C", "BTC option seller", "Candidate", "BTC", "Candidate short BTC volatility."),
        (
            "D",
            "BTC trend strategy",
            "Candidate",
            "BTC",
            "Path-dependent; static engine cannot represent trend convexity.",
        ),
        ("E", "BTC long volatility", "Candidate", "BTC", "Long OTM call and put; weekly roll."),
        (
            "MANUAL",
            "Manual BTC perp",
            "Manual",
            "BTC",
            "Suggestions only; never automatically reduced.",
        ),
    )
    with desk.lock:
        active = {p.strategy_id or "MANUAL" for p in desk.tick().book}
        return {
            "simulated": True,
            "run_id": desk.state["run_id"],
            "tick_index": desk.state["tick_index"],
            "configuration_note": "Demo configuration; not verified exchange attribution",
            "items": [
                {
                    "simulated": True,
                    "id": i,
                    "display_name": n,
                    "source": s,
                    "underlying": u,
                    "description": d,
                    "active": i in active,
                }
                for i, n, s, u, d in labels
            ],
        }
