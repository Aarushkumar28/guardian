"""Causal declarative rules share the original numerical execution engine."""

from dataclasses import asdict
from math import sqrt

import pytest

from guardian_api.backtest import AlphaTrend, BacktestConfig, execute
from guardian_api.custom_rules import CustomConfig, CustomRule, Indicator, IndicatorState
from guardian_api.market_data import Candle, Contract


def definition(**overrides):
    return {
        "name": "Independent EMA rule",
        "instrument": "BTCUSD",
        "indicators": [
            {"id": "fast", "kind": "ema", "period": 2},
            {"id": "slow", "kind": "ema", "period": 3},
        ],
        "entry": {"left": "fast", "operator": "crosses_above", "right": "slow"},
        "exit": {"left": "fast", "operator": "crosses_below", "right": "slow"},
        **overrides,
    }


def test_equivalent_rules_produce_identical_fills_and_returns() -> None:
    config = CustomConfig.model_validate(definition())
    custom = CustomRule("custom-fixture", "1", config)
    market = AlphaTrend(BacktestConfig(fast=2, slow=3))
    prices = [5, 4, 3, 6, 8, 9, 1, 2, 4, 5]
    bars = [Candle(i * 300, p, p, p, p, None) for i, p in enumerate(prices)]
    contract = Contract("BTCUSD", 1, "BTC", "USD", 1, 0.01)
    a = execute(bars, contract, config.execution, "fixture", strategy=custom)
    b = execute(bars, contract, BacktestConfig(fast=2, slow=3), "fixture", strategy=market)
    assert a["metrics"] == b["metrics"]
    assert [row["ts"] for row in a["fills"]] == [row["ts"] for row in b["fills"]]
    assert [row["equity"] for row in a["equity"]] == [row["equity"] for row in b["equity"]]
    assert a["fills"][0]["ts"] == 1200


def test_threshold_references_and_wilder_rsi() -> None:
    values = definition(
        indicators=[{"id": "osc", "kind": "rsi", "period": 2}],
        entry={"left": "osc", "operator": "crosses_below", "right": 30},
        exit={"left": "osc", "operator": "crosses_above", "right": 60},
    )
    config = CustomConfig.model_validate(values)
    rule = CustomRule("custom-osc", "1", config)
    assert [rule.evaluate(p, False) for p in (100, 110, 100)] == [None, None, None]
    assert rule.evaluate(80, False) == "buy"
    assert rule.evaluate(90, True) is None
    resumed = CustomRule("custom-osc", "1", config)
    resumed.restore(rule.checkpoint())
    assert resumed.evaluate(120, True) == "sell"
    assert asdict(rule.spec)["source_type"] == "custom"
    with pytest.raises(ValueError, match="unknown"):
        CustomConfig.model_validate({**values, "entry": {**values["entry"], "left": "unknown"}})
    with pytest.raises(ValueError, match="threshold"):
        CustomConfig.model_validate({**values, "exit": {**values["exit"], "right": 101}})
    with pytest.raises(ValueError, match="shorter"):
        CustomConfig.model_validate(
            definition(
                indicators=[
                    {"id": "fast", "kind": "ema", "period": 10},
                    {"id": "slow", "kind": "ema", "period": 3},
                ]
            )
        )


def test_threshold_does_not_trade_ahead_of_declared_warmup() -> None:
    config = CustomConfig.model_validate(
        definition(
            indicators=[
                {"id": "price", "kind": "close"},
                {"id": "average", "kind": "sma", "period": 3},
            ],
            entry={"left": "price", "operator": "above", "right": 1},
            exit={"left": "price", "operator": "below", "right": "average"},
        )
    )
    rule = CustomRule("custom-warmup", "1", config)
    assert [rule.evaluate(price, False) for price in (100, 101, 102)] == [None, None, "buy"]


def test_custom_momentum_entry_and_exit_use_returns_over_the_declared_period() -> None:
    config = CustomConfig.model_validate(
        definition(
            indicators=[{"id": "momentum", "kind": "momentum", "period": 2}],
            entry={"left": "momentum", "operator": "crosses_above", "right": 0.1},
            exit={"left": "momentum", "operator": "crosses_below", "right": 0},
        )
    )
    rule = CustomRule("custom-momentum", "1", config)
    assert [rule.evaluate(price, False) for price in (100, 102, 106)] == [None, None, None]
    assert rule.evaluate(120, False) == "buy"
    assert rule.evaluate(100, True) == "sell"


def test_custom_bollinger_uses_population_deviation_and_current_close() -> None:
    lower = IndicatorState(
        Indicator(id="lower", kind="bollinger", period=3, band="lower", deviations=2)
    )
    assert [lower.step(close) for close in (90, 100)] == [None, None]
    assert lower.step(110) == pytest.approx(100 - 2 * sqrt(200 / 3))
    assert lower.step(120) == pytest.approx(110 - 2 * sqrt(200 / 3))


@pytest.mark.parametrize(
    "changes",
    [
        {"timeframe": "15m"},
        {"indicators": [{"id": "unknown", "kind": "arbitrary_code"}]},
        {"entry": {"left": "fast", "operator": "eval", "right": "slow"}},
        {"execution": {"allocation": 1.5}},
    ],
)
def test_invalid_declarative_fields_are_rejected(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        CustomConfig.model_validate(definition(**changes))
