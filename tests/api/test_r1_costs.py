"""Candidate cost data comes from the frozen report's exposure functions."""

from guardian_api.catalog import Catalog
from guardian_risk.ledger import exposure_vectors


def test_e_costs_match_frozen_report_calculation() -> None:
    catalog = Catalog(k=120)
    tick = catalog.risk_tick(0)
    result = catalog.preview(0, "e")
    exposure = exposure_vectors(tick.candidates["E"], tick.market)[0]
    assert result["premium_paid_usd"] == sum(
        p.size * p.avg_price * p.instrument.multiplier for p in tick.candidates["E"]
    )
    assert result["theta_per_day_usd"] == sum(x.theta for x in exposure.by_underlying.values())
    assert result["costs_as_of"] == tick.market.ts.isoformat()
    assert catalog.preview(0, "d")["premium_paid_usd"] is None
