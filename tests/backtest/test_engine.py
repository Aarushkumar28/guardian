"""Independent hand calculations for a toy linear perpetual and causal fills."""

import pytest

from guardian_api.backtest import AlphaTrend, BacktestConfig, execute, run_identity
from guardian_api.market_data import Candle, Contract

START = 1_780_000_200


def rows(prices: list[float]) -> list[Candle]:
    return [Candle(START + i * 300, p, p, p, p, None) for i, p in enumerate(prices)]


def test_ema_warmup_crossovers_and_no_pyramiding() -> None:
    config = BacktestConfig(fast=2, slow=3)
    strategy = AlphaTrend(config)
    assert [strategy.evaluate(p, False) for p in (5, 4, 3)] == [None, None, None]
    assert strategy.evaluate(6, False) == "buy"
    assert strategy.evaluate(7, True) is None
    assert strategy.evaluate(1, True) == "sell"
    assert strategy.evaluate(0.9, False) is None


def test_causal_linear_futures_costs_and_reconciliation() -> None:
    contract = Contract("BTCUSD", 27, "BTC", "USD", 1, 0.01)
    config = BacktestConfig(
        fast=2, slow=3, initial_capital=1000, allocation=0.25, fee_bps=10, slippage_bps=100
    )
    bars = rows([5, 4, 3, 6, 8, 1, 2])
    result = execute(bars, contract, config, "dataset-a")
    assert result == execute(bars, contract, config, "dataset-a")
    assert result["run_id"] != run_identity("dataset-b", config)
    assert result["run_id"] != run_identity("dataset-a", config.model_copy(update={"fast": 1}))
    entry, exit_ = result["fills"]
    assert entry["ts"] == bars[4].ts and result["signals"][0]["ts"] == bars[4].ts
    assert exit_["ts"] == bars[6].ts
    assert entry["decision_bar_ts"] == bars[3].ts
    assert entry["contracts"] == exit_["contracts"] == 30
    assert entry["price"] == pytest.approx(8.08)
    assert exit_["price"] == pytest.approx(1.98)
    assert result["equity"][4]["unrealized_pnl"] == pytest.approx(-2.4)
    assert result["metrics"]["realized_pnl"] == pytest.approx(-183)
    assert result["metrics"]["fees"] == pytest.approx(0.3018)
    assert result["metrics"]["slippage_cost"] == pytest.approx(3)
    assert result["metrics"]["transaction_costs"] == pytest.approx(3.3018)
    assert result["metrics"]["ending_equity"] == pytest.approx(816.6982)
    assert abs(result["metrics"]["reconciliation_error"]) < 1e-9
    assert result["metrics"]["completed_trades"] == 1
    assert result["metrics"]["exposure_seconds"] == 600


def test_prefix_last_signal_and_open_position() -> None:
    contract = Contract("BTCUSD", 27, "BTC", "USD", 1, 0.01)
    config = BacktestConfig(fast=2, slow=3, initial_capital=100)
    prefix = rows([5, 4, 3, 6])
    partial = execute(prefix, contract, config, "prefix")
    assert partial["fills"] == []
    assert partial["orders"][-1]["status"] == "unfilled_no_next_bar"
    extended = execute(rows([5, 4, 3, 6, 8, 9]), contract, config, "extended")
    assert [p["equity"] for p in partial["equity"]] == [p["equity"] for p in extended["equity"][:4]]
    assert extended["metrics"]["completed_trades"] == 0
    assert extended["equity"][-1]["contracts"] > 0
    assert extended["metrics"]["ending_equity"] > config.initial_capital
    assert extended["metrics"]["win_rate"] is None
    assert extended["metrics"]["sharpe"] is None
    with pytest.raises(ValueError, match="contiguous"):
        execute(rows([5, 4, 3, 6, 7, 8, 9, 10])[1::2], contract, config, "gap")


def test_numeric_defaults_have_canonical_identity() -> None:
    defaults = BacktestConfig()
    explicit = BacktestConfig(
        fast=20,
        slow=50,
        initial_capital=10000.0,
        allocation=0.25,
        fee_bps=5.0,
        slippage_bps=2.0,
    )
    assert run_identity("dataset", defaults) == run_identity("dataset", explicit)


def test_entry_sizing_reserves_fees_when_allocation_is_full() -> None:
    contract = Contract("BTCUSD", 27, "BTC", "USD", 1, 0.01)
    config = BacktestConfig(
        fast=2,
        slow=3,
        initial_capital=1000,
        allocation=1,
        fee_bps=100,
        slippage_bps=0,
    )
    result = execute(rows([5, 4, 3, 6, 100, 110]), contract, config, "gap-up")
    (fill,) = result["fills"]
    assert fill["contracts"] == 9
    assert fill["contracts"] * fill["price"] + fill["fee"] <= 1000
    assert result["metrics"]["unrealized_pnl"] == 90
