"""Causal fills, accounting, costs and MANUAL strategy regression tests."""

from guardian_sim.market import generate_market_path, market_state
from guardian_sim.strategies import StrategySimulation


def test_strategies_emit_costed_fills_and_weekend_positions() -> None:
    path = generate_market_path("calm_to_spike", 42)
    sim = StrategySimulation()
    for day in range(12):
        market = market_state(path, day, 0.25)
        sim.step(market, day, path.dates[day], path.returns["BTC"][:day])
        assert all(p.simulated and p.instrument.simulated for p in sim.positions)
        if path.dates[day].weekday() == 5:
            assert any(p.strategy_id == "B" for p in sim.positions)
    assert {f.strategy_id for f in sim.fills} == {"A", "B", "C", "D", "E", None}
    assert all(f.simulated and f.fee > 0 and f.client_order_id for f in sim.fills)
    assert len({f.id for f in sim.fills}) == len(sim.fills)
    assert all(p.instrument.kind.value == "perp" for p in sim.positions if p.strategy_id == "D")


def test_round_trip_costs_are_accounted_and_repeat_step_is_idempotent() -> None:
    path = generate_market_path("calm_to_spike", 42)
    market = market_state(path, 0, 0.25)
    sim = StrategySimulation()
    sim.step(market, 0, path.dates[0], path.returns["BTC"][:0])
    before = sim.equity(market)
    count = len(sim.fills)
    sim.step(market, 0, path.dates[0], path.returns["BTC"][:0])
    assert len(sim.fills) == count
    assert all(before[key] < 0 for key in ("A", "C", "MANUAL"))
    assert before["B"] == before["D"] == 0


def test_long_vol_candidate_and_expiry_guard() -> None:
    from datetime import timedelta

    from guardian_risk.models import Side

    path = generate_market_path("calm_to_spike", 42)
    market = market_state(path, 0, 0.25)
    sim = StrategySimulation()
    sim.step(market, 0, path.dates[0], path.returns["BTC"][:0])
    legs = [p for p in sim.positions if p.strategy_id == "E"]
    assert len(legs) == 2 and all(p.size == 0.4 for p in legs)
    assert all(f.side == Side.BUY for f in sim.fills if f.strategy_id == "E")
    for p in sim.positions:
        if p.strategy_id == "C":
            p.instrument.expiry = market.ts + timedelta(hours=1)
    sim.step(market, 0, path.dates[0], path.returns["BTC"][:0])
    assert all(
        (p.instrument.expiry - market.ts).total_seconds() / 86400 >= 2.25
        for p in sim.positions
        if p.instrument.expiry
    )
