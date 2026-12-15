"""ES diagnostics preserve numerical results."""

from guardian_sim.replay import Replay


def test_es_drop_is_reported_without_altering_es() -> None:
    replay = Replay(seed=42, k=3000)
    replay.finish()
    warning = next(w for w in replay.warnings if w["index"] == 94)
    assert warning["current_es95"] == 0
    assert warning["raw_tail_mean"] < 0
    assert warning["coverage_valid"]
    assert "current_book_previous_market_es95" in warning
    assert "iv_change" in warning and "remaining_life_days" in warning
