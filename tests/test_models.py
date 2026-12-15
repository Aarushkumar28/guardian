"""Contract tests for the ten shared models."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from guardian_risk.models import (
    Archetype,
    AuditEvent,
    CollisionPair,
    CollisionReport,
    ConfidenceLevel,
    Fill,
    Fingerprint,
    GuardianModel,
    Instrument,
    InstrumentKind,
    Intervention,
    InterventionAction,
    InterventionStatus,
    LadderLevel,
    MarketState,
    Position,
    PreviewResult,
    RiskReport,
    ShockReplay,
    Side,
)

NOW = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
EXPIRY = datetime(2026, 2, 1, 8, 0, tzinfo=UTC)


def call() -> Instrument:
    return Instrument(
        symbol="C-BTC-100000-010226",
        underlying="BTC",
        kind=InstrumentKind.CALL,
        strike=100_000,
        expiry=EXPIRY,
        multiplier=0.001,
    )


def perp() -> Instrument:
    return Instrument(symbol="BTCUSD", underlying="BTC", kind=InstrumentKind.PERP)


def build_models() -> list[GuardianModel]:
    return [
        call(),
        Fill(
            id="fill-1",
            ts=NOW,
            strategy_id="s-btc-short-vol",
            instrument=call(),
            side=Side.SELL,
            size=10,
            price=1_250.5,
            fee=1.25,
            client_order_id="coid-1",
        ),
        Position(strategy_id="s-btc-short-vol", instrument=call(), size=-10, avg_price=1_250.5),
        MarketState(
            ts=NOW,
            spot={"BTC": 100_000.0, "ETH": 4_000.0},
            atm_iv={"BTC": 0.55, "ETH": 0.7},
            rate=0.04,
        ),
        RiskReport(
            es95=1_200.0,
            var95=900.0,
            contributions={"s-btc-short-vol": 700.0, "s-eth-short-vol": 500.0},
            shares={"s-btc-short-vol": 0.5, "s-eth-short-vol": 0.5},
            ci_low=900.0,
            ci_high=1_600.0,
            confidence=ConfidenceLevel.HIGH,
        ),
        CollisionReport(
            pairs=[
                CollisionPair(
                    a="s-btc-short-vol",
                    b="s-eth-short-vol",
                    score=0.82,
                    cos=0.9,
                    rho_calm=0.2,
                    rho_stress=0.85,
                    coexceed=0.7,
                    reason="Shared short vega in a volatility spike.",
                )
            ]
        ),
        Fingerprint(
            strategy_id="s-btc-short-vol",
            probs={
                Archetype.SHORT_VOL: 0.7,
                Archetype.CARRY: 0.2,
                Archetype.DIRECTIONAL: 0.1,
            },
            confidence=0.78,
            top_factors=["vega", "iv_change"],
        ),
        PreviewResult(
            candidate_id="s-eth-short-vol",
            allocation=20_000.0,
            es_before=1_200.0,
            es_after=1_650.0,
            delta_pct=37.5,
            marginal=450.0,
            collisions=[],
            shock_replay=[ShockReplay(day=date(2026, 1, 2), loss_without=900.0, loss_with=1_300.0)],
        ),
        Intervention(
            id="int-1",
            ts=NOW,
            strategy_id="s-eth-short-vol",
            level=LadderLevel.AMBER,
            action=InterventionAction.SCALE,
            params={"scale": 0.72},
            facts={"usage": 0.93, "threshold": 0.9},
            status=InterventionStatus.PENDING,
            explanation="Scale the strategy to keep portfolio ES under budget.",
        ),
        AuditEvent(
            id="audit-1",
            ts=NOW,
            type="gate.decision",
            rule_id="gate.share",
            actor="guardian-gate",
            payload={"decision": "scale", "symbol": "ETHUSD"},
        ),
    ]


def test_all_ten_contracts_round_trip() -> None:
    models = build_models()
    assert len(models) == 10
    for model in models:
        payload = model.model_dump_json()
        restored = type(model).model_validate_json(payload)
        assert restored == model


def test_every_contract_is_simulated_by_default() -> None:
    for model in build_models():
        assert model.simulated is True
        assert '"simulated":true' in model.model_dump_json()


def test_option_instrument_requires_strike_and_expiry() -> None:
    with pytest.raises(ValidationError):
        Instrument(symbol="C-BTC-1", underlying="BTC", kind=InstrumentKind.CALL)


def test_perp_instrument_rejects_option_fields() -> None:
    with pytest.raises(ValidationError):
        Instrument(
            symbol="BTCUSD",
            underlying="BTC",
            kind=InstrumentKind.PERP,
            strike=100.0,
        )


def test_collision_score_is_bounded() -> None:
    with pytest.raises(ValidationError):
        CollisionPair(
            a="a",
            b="b",
            score=1.01,
            cos=0.0,
            rho_calm=0.0,
            rho_stress=0.0,
            coexceed=0.0,
            reason="out of range",
        )


def test_fingerprint_probabilities_must_sum_to_one() -> None:
    with pytest.raises(ValidationError):
        Fingerprint(
            strategy_id="s",
            probs={Archetype.SHORT_VOL: 0.5, Archetype.CARRY: 0.2},
            confidence=0.5,
        )


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Position(strategy_id="s", instrument=perp(), size=1, avg_price=1, surprise=True)
