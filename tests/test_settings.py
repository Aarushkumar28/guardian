"""Settings parsing tests."""

from __future__ import annotations

from guardian_api.settings import Settings

ENV_KEYS = [
    "GUARDIAN_MODE",
    "ENFORCEMENT",
    "GUARDIAN_DB_PATH",
    "GUARDIAN_CORS_ORIGINS",
    "ANTHROPIC_API_KEY",
    "DELTA_API_KEY",
    "DELTA_API_SECRET",
    "GUARDIAN_GATE_SECRET",
]


def test_safety_defaults(monkeypatch) -> None:
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    settings = Settings(_env_file=None)
    assert settings.mode == "replay"
    assert settings.enforcement == "suggest"
    assert settings.anthropic_api_key is None
    assert settings.delta_api_key is None


def test_env_parsing_and_blank_secrets(monkeypatch) -> None:
    monkeypatch.setenv("GUARDIAN_MODE", "testnet")
    monkeypatch.setenv("ENFORCEMENT", "auto")
    monkeypatch.setenv("GUARDIAN_CORS_ORIGINS", "http://a.test, http://b.test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
    monkeypatch.setenv("DELTA_API_KEY", "read-only-key")
    settings = Settings(_env_file=None)
    assert settings.mode == "testnet"
    assert settings.enforcement == "auto"
    assert settings.cors_origins == ["http://a.test", "http://b.test"]
    assert settings.anthropic_api_key is None
    assert settings.delta_api_key is not None
