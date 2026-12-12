"""Environment-backed settings for the Guardian API.

Secrets are read from the environment only and are never logged or committed.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Mode = Literal["replay", "testnet", "live"]
Enforcement = Literal["off", "suggest", "auto"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    mode: Mode = Field(default="replay", validation_alias="GUARDIAN_MODE")
    enforcement: Enforcement = Field(default="suggest", validation_alias="ENFORCEMENT")
    db_path: Path = Field(default=Path("data/guardian.db"), validation_alias="GUARDIAN_DB_PATH")
    market_db_path: Path = Field(
        default=Path("data/market.db"), validation_alias="GUARDIAN_MARKET_DB_PATH"
    )
    historical_paper_db_path: Path | None = Field(
        default=None, validation_alias="GUARDIAN_HISTORICAL_PAPER_DB_PATH"
    )
    market_experience: bool = Field(default=False, validation_alias="GUARDIAN_MARKET_EXPERIENCE")
    live_workspace: bool = Field(default=False, validation_alias="GUARDIAN_LIVE_WORKSPACE")
    live_paper_enabled: bool = Field(default=False, validation_alias="GUARDIAN_LIVE_PAPER_ENABLED")
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:8080"],
        validation_alias="GUARDIAN_CORS_ORIGINS",
    )
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    delta_api_key: SecretStr | None = Field(default=None, validation_alias="DELTA_API_KEY")
    delta_api_secret: SecretStr | None = Field(default=None, validation_alias="DELTA_API_SECRET")
    gate_secret: SecretStr | None = Field(default=None, validation_alias="GUARDIAN_GATE_SECRET")

    replay_artifact_path: Path | None = Field(
        default=None, validation_alias="GUARDIAN_REPLAY_ARTIFACT"
    )
    allow_auto: bool = Field(default=False, validation_alias="GUARDIAN_ALLOW_AUTO")
    option_lot_step: Decimal = Field(
        default=Decimal("1"), gt=0, validation_alias="GUARDIAN_OPTION_LOT_STEP"
    )
    perp_lot_step: Decimal = Field(
        default=Decimal("0.001"), gt=0, validation_alias="GUARDIAN_PERP_LOT_STEP"
    )
    paper_webhook_secret: SecretStr | None = None
    paper_demo_auto: bool = False
    display_currency: Literal["USD", "INR"] = "INR"
    usd_inr_rate: float = Field(default=92.97, gt=0, allow_inf_nan=False)
    usd_inr_date: date = date(2026, 12, 4)
    usd_inr_source: str = "Federal Reserve H.10 via FRED"
    fit_budget_pct: float = Field(default=25, ge=0, le=100)
    pct_min_base: float = Field(default=500, ge=0, validation_alias="GUARDIAN_PCT_MIN_BASE")

    @field_validator(
        "anthropic_api_key",
        "delta_api_key",
        "delta_api_secret",
        "gate_secret",
        "paper_webhook_secret",
        mode="before",
    )
    @classmethod
    def _blank_secret_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process settings. Cached; tests construct Settings directly."""
    return Settings()
