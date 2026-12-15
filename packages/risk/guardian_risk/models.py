"""Pydantic v2 data contracts shared across Guardian.

Every contract carries ``simulated: bool``. It defaults to ``True`` because
Guardian is a simulated risk desk by default; a producer must explicitly set
it to ``False`` only for values that came from a real feed or order.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class GuardianModel(BaseModel):
    """Base model with strict fields and an explicit simulated flag."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    simulated: bool = Field(
        default=True,
        description="True unless this value came from a real-money feed or order.",
    )


class InstrumentKind(StrEnum):
    CALL = "call"
    PUT = "put"
    PERP = "perp"
    PROXY = "proxy"


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


class ConfidenceLevel(StrEnum):
    HIGH = "high"
    LOW = "low"


class LadderLevel(StrEnum):
    GREEN = "green"
    AMBER = "amber"
    RED = "red"


class InterventionStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    APPLIED = "applied"
    EXPIRED = "expired"


class InterventionAction(StrEnum):
    SCALE = "scale"
    PAUSE = "pause"
    HEDGE = "hedge"
    CLOSE = "close"
    NOTIFY = "notify"


class Archetype(StrEnum):
    SHORT_VOL = "short_vol"
    LONG_VOL = "long_vol"
    DIRECTIONAL = "directional"
    CARRY = "carry"
    MEAN_REVERSION = "mean_reversion"
    LIQUIDITY_HUNGRY = "liquidity_hungry"


class ProxyParams(GuardianModel):
    """Parameters for a linear proxy payoff used for synthetic strategies.

    P&L per unit = ``spot_beta * r + abs_spot_beta * |r| + iv_beta * dIV`` where
    ``r`` is the relative spot move and ``dIV`` the additive IV change. This is
    a documented proxy, not a tradeable instrument.
    """

    spot_beta: float = 0.0
    abs_spot_beta: float = 0.0
    iv_beta: float = 0.0


class Instrument(GuardianModel):
    symbol: str = Field(min_length=1)
    underlying: str = Field(min_length=1)
    kind: InstrumentKind
    strike: float | None = Field(default=None, gt=0)
    expiry: datetime | None = None
    multiplier: float = Field(default=1.0, gt=0)
    proxy: ProxyParams | None = None

    @model_validator(mode="after")
    def _option_fields(self) -> Self:
        if self.kind in (InstrumentKind.PERP, InstrumentKind.PROXY):
            if self.strike is not None or self.expiry is not None:
                raise ValueError(f"{self.kind.value} instruments must not carry strike or expiry")
            if self.kind is InstrumentKind.PROXY and self.proxy is None:
                raise ValueError("proxy instruments require proxy parameters")
            if self.kind is InstrumentKind.PERP and self.proxy is not None:
                raise ValueError("perp instruments must not carry proxy parameters")
        else:
            if self.strike is None or self.expiry is None:
                raise ValueError("option instruments require strike and expiry")
            if self.proxy is not None:
                raise ValueError("option instruments must not carry proxy parameters")
        return self


class Fill(GuardianModel):
    id: str = Field(min_length=1)
    ts: datetime
    strategy_id: str | None = None
    instrument: Instrument
    side: Side
    size: float = Field(gt=0)
    price: float = Field(gt=0)
    fee: float = 0.0
    client_order_id: str | None = None


class Position(GuardianModel):
    strategy_id: str | None = None
    instrument: Instrument
    size: float
    avg_price: float = Field(ge=0)


class MarketState(GuardianModel):
    ts: datetime
    spot: dict[str, float] = Field(min_length=1)
    atm_iv: dict[str, float] = Field(min_length=1)
    rate: float


class RiskReport(GuardianModel):
    coverage_valid: bool = True
    coverage_note: str = ""
    es95: float = Field(ge=0)
    var95: float = Field(ge=0)
    contributions: dict[str, float]
    shares: dict[str, float]
    ci_low: float
    ci_high: float
    confidence: ConfidenceLevel


class CollisionPair(GuardianModel):
    n_calm: int = 0
    n_normal: int = 0
    n_stress: int = 0
    rho_calm_ci: tuple[float, float] | None = None
    rho_stress_ci: tuple[float, float] | None = None
    jump_ci: tuple[float, float] | None = None
    low_confidence: bool = False
    a: str = Field(min_length=1)
    b: str = Field(min_length=1)
    score: float = Field(ge=0, le=1)
    cos: float = Field(ge=-1, le=1)
    rho_calm: float = Field(ge=-1, le=1)
    rho_stress: float = Field(ge=-1, le=1)
    jump: float = Field(ge=-2, le=2, default=0.0)
    coexceed: float = Field(ge=0, le=1)
    reason: str = Field(min_length=1)


class CollisionReport(GuardianModel):
    pairs: list[CollisionPair] = Field(default_factory=list)


class Fingerprint(GuardianModel):
    strategy_id: str = Field(min_length=1)
    probs: dict[Archetype, float]
    confidence: float = Field(ge=0, le=1)
    top_factors: list[str] = Field(default_factory=list)

    @field_validator("probs")
    @classmethod
    def _probabilities(cls, value: dict[Archetype, float]) -> dict[Archetype, float]:
        if not value:
            raise ValueError("fingerprint probabilities must not be empty")
        if any(prob < 0 or prob > 1 for prob in value.values()):
            raise ValueError("fingerprint probabilities must lie in [0, 1]")
        if abs(sum(value.values()) - 1.0) > 1e-6:
            raise ValueError("fingerprint probabilities must sum to 1")
        return value


class ShockReplay(GuardianModel):
    day: date
    loss_without: float
    loss_with: float


class PreviewResult(GuardianModel):
    candidate_id: str = Field(min_length=1)
    allocation: float = Field(ge=0)
    es_before: float = Field(ge=0)
    es_after: float = Field(ge=0)
    delta_pct: float
    marginal: float
    collisions: list[CollisionPair] = Field(default_factory=list)
    shock_replay: list[ShockReplay] = Field(default_factory=list)
    rank: int = Field(default=0, ge=0)


class Intervention(GuardianModel):
    id: str = Field(min_length=1)
    ts: datetime
    strategy_id: str = Field(min_length=1)
    level: LadderLevel
    action: InterventionAction
    params: dict[str, Any] = Field(default_factory=dict)
    facts: dict[str, Any] = Field(default_factory=dict)
    status: InterventionStatus
    explanation: str


class AuditEvent(GuardianModel):
    id: str = Field(min_length=1)
    ts: datetime
    type: str = Field(min_length=1)
    rule_id: str = Field(min_length=1)
    actor: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)


__all__ = [
    "Archetype",
    "AuditEvent",
    "CollisionPair",
    "CollisionReport",
    "ConfidenceLevel",
    "Fill",
    "Fingerprint",
    "Instrument",
    "InstrumentKind",
    "Intervention",
    "InterventionAction",
    "InterventionStatus",
    "LadderLevel",
    "MarketState",
    "Position",
    "PreviewResult",
    "ProxyParams",
    "RiskReport",
    "ShockReplay",
    "Side",
]
