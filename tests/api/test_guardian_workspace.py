from guardian_risk.linear_stress import fixed_shock


def test_fixed_shock_offsets_signed_positions_and_ignores_other_markets() -> None:
    rows = [("alpha", "BTCUSD", 1000.0), ("beta", "BTCUSD", -300.0), ("alpha", "ETHUSD", 4000.0)]
    assert fixed_shock(rows, "BTCUSD", -0.20) == {"alpha": -200.0, "beta": 60.0}
    assert fixed_shock(rows, "BTCUSD", 0.20) == {"alpha": 200.0, "beta": -60.0}
