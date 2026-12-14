"""Replay clock uses explicit elapsed input, never wall time."""

import pytest

from guardian_sim.clock import ReplayClock


def test_play_pause_speed_and_seek() -> None:
    clock = ReplayClock(length=20)
    assert clock.advance(3) == 0
    clock.play()
    assert clock.advance(2.5) == 2
    clock.set_speed(2)
    assert clock.advance(1) == 4
    clock.pause()
    assert clock.advance(99) == 4
    clock.seek(1)
    assert clock.index == 1
    clock.play()
    assert clock.advance(100) == 19
    assert not clock.playing
    for speed in (0, -1, float("nan")):
        with pytest.raises(ValueError):
            clock.set_speed(speed)
    with pytest.raises(ValueError):
        clock.seek(20)
    with pytest.raises(ValueError):
        clock.advance(-1)
