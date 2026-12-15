"""Strict API request contracts; trading secrets remain environment-only."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Seek(RequestModel):
    tick_index: int | None = Field(default=None, ge=0)
    timestamp: str | None = None


class Speed(RequestModel):
    speed: float = Field(ge=1, le=20)


class Reset(RequestModel):
    preset: Literal["calm_to_spike", "long_run", "volmageddon_2018", "covid_march_2020"] = (
        "calm_to_spike"
    )


class Preview(RequestModel):
    candidate_id: Literal["c", "d", "e", "C", "D", "E"]
    allocation_usd: float = Field(default=50000, ge=0)


class Decision(RequestModel):
    note: str = Field(default="", max_length=500)


class Kill(RequestModel):
    reason: str = Field(default="", max_length=500)


class UpdateSettings(RequestModel):
    enforcement_mode: Literal["off", "suggest", "auto"] = "suggest"
    preauth_max_reduction_pct: float = Field(default=20, ge=0, le=100)


class Signal(RequestModel):
    signal_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    symbol: str = Field(min_length=1, max_length=150)
    side: Literal["buy", "sell"]
    size: Decimal = Field(gt=0, decimal_places=6, max_digits=20)
    reduce_only: bool = False


class Preflight(RequestModel):
    symbol: str = Field(min_length=1, max_length=150)
    side: Literal["buy", "sell"]
    size: Decimal = Field(gt=0, decimal_places=6, max_digits=20)


class PaperOrder(Preflight):
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9_-]{8,80}$")
    run_id: str = Field(min_length=1, max_length=80)
    tick_index: int = Field(ge=0)
    confirm_override: bool = False
