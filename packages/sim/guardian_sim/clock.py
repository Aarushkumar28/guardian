"""Deterministic replay controls driven by explicit elapsed tick units."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class ReplayClock:
    """Cursor = min(length - 1, cursor + elapsed * speed) while playing."""

    length: int
    cursor: float = 0
    speed: float = 1
    playing: bool = False
    simulated: bool = True

    def __post_init__(self) -> None:
        if self.length <= 0:
            raise ValueError("length must be positive")
        self.set_speed(self.speed)
        self.seek(self.cursor)

    @property
    def index(self) -> int:
        return int(self.cursor)

    def play(self) -> None:
        self.playing = True

    def pause(self) -> None:
        self.playing = False

    def seek(self, index: float) -> None:
        if not math.isfinite(index) or not 0 <= index < self.length:
            raise ValueError("seek outside replay")
        self.cursor = index

    def set_speed(self, speed: float) -> None:
        if not math.isfinite(speed) or speed <= 0:
            raise ValueError("speed must be positive and finite")
        self.speed = speed

    def advance(self, elapsed: float) -> int:
        if not math.isfinite(elapsed) or elapsed < 0:
            raise ValueError("elapsed must be finite and non-negative")
        if self.playing:
            self.cursor = min(self.length - 1, self.cursor + elapsed * self.speed)
            if self.index == self.length - 1:
                self.pause()
        return self.index
