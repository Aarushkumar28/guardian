from datetime import UTC, datetime

from guardian_risk.models import Instrument, InstrumentKind, MarketState, Position
from guardian_risk.portfolio_overlap import exposure_pairs, stress_rows


def test_shared_grid_and_overlap_distinguish_same_asset_and_opposite_direction() -> None:
    market = MarketState(
        ts=datetime(2026, 1, 1, tzinfo=UTC),
        spot={"BTC": 100, "ETH": 50},
        atm_iv={"BTC": 0.5, "ETH": 0.4},
        rate=0,
    )
    btc = Instrument(symbol="BTCUSD", underlying="BTC", kind=InstrumentKind.PERP)
    eth = Instrument(symbol="ETHUSD", underlying="ETH", kind=InstrumentKind.PERP)
    book = [
        Position(strategy_id="first", instrument=btc, size=2, avg_price=100),
        Position(strategy_id="same", instrument=btc, size=1, avg_price=100),
        Position(strategy_id="opposite", instrument=btc, size=-1, avg_price=100),
        Position(strategy_id="other", instrument=eth, size=1, avg_price=50),
    ]
    pairs = {(r.left, r.right): r for r in exposure_pairs(book, market)}
    assert pairs["first", "same"].overlap == 1
    assert pairs["first", "opposite"].overlap == -1
    assert pairs["first", "other"].overlap == 0
    for row in stress_rows(book[:1], book[:2], market):
        assert abs(row.pnl_after - row.pnl_before * 1.5) < 1e-10


def test_trend_direction_is_set_before_the_shock() -> None:
    from guardian_risk.historical_shock import shock_day

    prior = [0.003, 0.008, -0.002] * 10
    up = shock_day(0, 100, 110, prior)
    down = shock_day(0, 100, 90, prior)
    assert up is not None and down is not None
    assert up.trend_pnl > 0 > down.trend_pnl
    assert up.options_pnl < 0 and down.options_pnl < 0
    assert shock_day(0, 100, 101, prior) is None
