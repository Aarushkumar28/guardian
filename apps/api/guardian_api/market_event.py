"""Normalized closed-candle event consumed by paper execution in every market mode."""

from dataclasses import dataclass
from typing import Literal

from guardian_api.market_data import Candle
from guardian_api.paper_storage import STEP


@dataclass(frozen=True)
class ClosedMarketEvent:
    session_id: str
    source: Literal["historical_replay", "delta_india_live", "synthetic"]
    opened_at: int
    candles: dict[str, Candle]

    @property
    def closed_at(self) -> int:
        return self.opened_at + STEP

    def __post_init__(self) -> None:
        if not self.candles or any(bar.ts != self.opened_at for bar in self.candles.values()):
            raise ValueError("market event candles must share an opening timestamp")
