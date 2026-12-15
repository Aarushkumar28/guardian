"""Registered strategies use versioned, deterministic causal rules."""

import pytest

from guardian_api.backtest import execute
from guardian_api.desk import DeskError
from guardian_api.market_data import Candle, Contract
from guardian_api.strategy_registry import definitions, resolve


def test_momentum_warmup_crossings_and_restart() -> None:
    values = {"lookback": 2, "entry_threshold": 0.1, "exit_threshold": -0.1}
    rule, _, _ = resolve("btc-momentum", values)
    assert [rule.evaluate(p, False) for p in (10, 10, 10)] == [None, None, None]
    assert rule.evaluate(12, False) == "buy"
    assert rule.evaluate(12, True) is None
    resumed, _, _ = resolve("btc-momentum", values)
    resumed.restore(rule.checkpoint())
    assert resumed.evaluate(9, True) == "sell"
    assert resumed.evaluate(8, False) is None
    with pytest.raises(DeskError, match="invalid_strategy_config"):
        resolve("btc-momentum", {"exit_threshold": 0.05, "entry_threshold": 0.01})


def test_mean_reversion_mean_exit_and_constant_window() -> None:
    rule, _, _ = resolve("btc-mean-reversion", {"lookback": 3, "deviations": 1})
    assert [rule.evaluate(p, False) for p in (10, 10, 10)] == [None, None, None]
    assert rule.evaluate(11, False) is None
    assert rule.evaluate(8, False) == "buy"
    assert rule.evaluate(8, True) is None
    assert rule.evaluate(10, True) == "sell"


@pytest.mark.parametrize("strategy_id", [d["strategy_id"] for d in definitions()])
def test_each_listing_executes_to_versioned_equity(strategy_id: str) -> None:
    rule, config, _ = resolve(strategy_id)
    prices = [100 + (i % 17) * (1 if (i // 17) % 2 else -1) for i in range(250)]
    prices[101] = 60  # One observed-style large downside outlier crosses the default lower band.
    bars = [Candle(i * 300, p, p, p, p, None) for i, p in enumerate(prices)]
    contract = Contract(rule.spec.instrument, 1, rule.spec.instrument[:3], "USD", 1, 0.01)
    result = execute(bars, contract, config, "fixture", strategy=rule)
    assert result["strategy_version"] == "1.0.0"
    assert len(result["equity"]) == len(prices)
    assert result["fills"]
    assert all(fill["ts"] - fill["decision_bar_ts"] == 300 for fill in result["fills"])
    clone, cfg, _ = resolve(strategy_id)
    assert result == execute(bars, contract, cfg, "fixture", strategy=clone)
