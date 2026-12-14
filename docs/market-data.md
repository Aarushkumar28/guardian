# Historical Delta data and AlphaTrend BTC

Phase 4 uses the same Delta India candle and contract validation for [Live Paper Trading](live-paper.md). Live session candles and their receipts are stored in the paper ledger, separate from the immutable historical manifests used here.

## Reproduce the dataset

Run from the repository root. Both commands use only unauthenticated public reads. The second command fills missing intervals and skips stored finalized candles.

```sh
uv run python scripts/ingest_history.py \
  --symbols BTCUSD ETHUSD --resolution 5m \
  --start 2026-06-14T00:00:00Z --end 2026-12-11T00:00:00Z

uv run python scripts/ingest_history.py --incremental \
  --start 2026-06-14T00:00:00Z --end 2026-12-11T00:00:00Z
```

The configured file defaults to `data/market.db`. Set `GUARDIAN_MARKET_DB_PATH` for both ingestion and API, or pass the importer `--database` with the same path. Input times must include a UTC offset and be aligned to the selected candle interval. Supported fixed intervals are 1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h and 1d. Phase 1's strategy uses BTCUSD at 5m. The final eligible candle closes at the exclusive end. Exit code 2 reports gaps, invalid bars or a requested end beyond the completed UTC boundary. The importer prints a manifest per instrument.

The adapter batches at most 1,999 intervals with Unix-second `start` and `end=exclusive_stop−1`, against Delta's 2,000-row limit. It retries selected transient HTTP failures and honors the 429 reset header in milliseconds. It fetches linear perpetual specs from the regional product endpoint. The candle time is the opening timestamp. A separate live public read verified that six consecutive completed 5m OHLCV bars per instrument matched aggregation of the five 1m bars beginning at each 5m timestamp. Delta returned the in-progress 5m bucket for a direct query on both symbols. The importer anchors its finalization cutoff to the UTC clock at the start of a retrieval. It never publishes the open bucket. [Delta India API documentation](https://docs.delta.exchange/)

SQLite in WAL mode persists observed rows with uniqueness on `(source, symbol, resolution, ts)`, UTC retrieval time and a finalized flag. Source identifies Delta India production traded candles. These are distinct from marks and funding. A transaction publishes accepted observations and a manifest per instrument. The manifest has requested/finalized/actual exclusive bounds, timestamp coverage, duplicate and validation diagnostics, source endpoint, contract units, retrieval time, schema version and a SHA-256 identity over canonical normalized data and validation evidence. Conflicting revisions to a finalized published candle produce validation failures while leaving the existing version intact. Gaps stay explicit. New data may extend coverage without changing existing eligible manifests. The API rechecks the manifest identity before the initial backtest. The file lives under ignored local data. The repository contains small fixtures for CI.

## Observed extraction

| Symbol | Opening UTC window | Rows | Missing / duplicates / invalid | Contract value | Price tick |
| --- | --- | ---: | --- | --- | --- |
| BTCUSD | 2026-06-14 00:00 through 2026-12-10 23:55 | 51,840 | 0 / 0 / 0 | 0.001 BTC | USD 0.50 |
| ETHUSD | Same UTC window | 51,840 | 0 / 0 / 0 | 0.01 ETH | USD 0.05 |

The fresh extract made 26 candle-page calls per instrument. The measured incremental repeat returned the same two dataset IDs with zero new rows and zero candle-page calls. Product IDs were 27 and 3136 respectively. Both contracts are linear and USD-settled. BTC manifest `b646dab1cc4b56443c676dc4a308a19f56dcdd82160a98aec2a5940402402d13`. ETH manifest `60a04ca3c3f3ae5b99a4110c01adf5e978f18bd2bf2bcc96c3fadd9cd7b84fe7`.

## Execution and financial assumptions

- **Rules.** AlphaTrend BTC 1.0.0 is fictional. The fast and slow EMAs use finalized closes. Each initializes with the arithmetic mean of its first N closes and thereafter updates with `EMA += (close − EMA) × 2/(N+1)`. The first completed pair establishes the initial spread. A later crossing above zero while flat opens one long position. A crossing below zero while long closes it. Defaults of 20 and 50 periods were specified before seeing results. No parameters were tuned.
- **Timing.** A signal records the originating candle open and its close timestamp. Fill execution uses the next consecutive candle's observed open with a modeled slippage adjustment. In a bar feed this is the next market interval, whose opening timestamp equals the prior candle's close boundary. A final signal remains unfilled. The engine rejects gaps and marks open ending positions to the last close. Warm-up uses only the selected period. No external market orders, funding, live subscription or look-ahead data enter the simulation.
- **Sizing and fills.** Default paper capital is $10,000 and the target is 25% of decision equity. The size is floored to one-contract lots, also constrained by available paper cash after modeled fees. The one-contract minimum is the integer-contract simulator convention. Slippage defaults to 2 bps of the next open per fill and prices round adversely to the product tick. Fees default to 5 bps of slipped fill notional. Both are configurable demonstration assumptions. No order-book depth, spread beyond modeled slippage or partial fill is modeled.
- **Linear perpetual accounting.** USD cash starts at capital. Each fill deducts its fee. Closing a position credits or debits `contracts × multiplier × (exit price − entry price)`. Entry notional limits sizing but does not become a spot-asset purchase. Unrealized P&L is `contracts × multiplier × (traded close − entry price)`. Equity is initial capital plus cumulative realized and unrealized P&L minus fees. Slippage is already embedded in fill prices and is displayed separately, including adverse tick rounding. Funding is **excluded**. Exchange margin, liquidation, leverage amplification and collateral transfers are unmodeled.
- **Metrics.** Net P&L is ending less starting equity. Total return is ending over starting equity less one. Drawdown is the largest fractional decline from the running peak, seeded at starting capital. Completed trades are matched entries and exits, with win rate based on positive P&L net of their fees. Exposure counts post-open held bars times their duration. Exposure fraction divides by elapsed sampled bars. Five-minute periodic returns are `E_t/E_(t−1)−1` at candle closes, with the first return unavailable. Annualized volatility is sample standard deviation times `sqrt(365 × 24 × 12)`. Sharpe uses arithmetic mean divided by sample standard deviation with the same scaling and a zero risk-free rate. Both require 288 valid five-minute returns and Sharpe additionally requires nonzero variance. The chart samples for display while metrics and the default equity API use every bar.

## Measured historical backtest

Observed BTCUSD data plus **simulated execution**, with unchanged defaults on the full 180-day dataset. Run `bd87c04e4865dbd8d6ac78ee49e1211fc2148917aba099b9ae498ed8c83d4944`.

| Metric | Observed run result |
| --- | ---: |
| Initial / ending equity | $10,000.00 / $7,988.86 |
| Net P&L / total return | −$2,011.14 / −20.11% |
| Maximum drawdown | 21.56% |
| Completed trades / win rate | 525 / 19.43% |
| Signals / simulated fills | 1,050 / 1,050 |
| Realized P&L before fees / unrealized | −$836.48 / $0.00 |
| Fees / slippage including tick rounding | $1,174.66 / $477.92 |
| Total transaction costs | $1,652.58 |
| Time in market | 2,168.25 h / 50.19% |
| Equity marks / return observations | 51,840 / 51,839 |
| Annualized volatility / Sharpe | 7.50% / −6.03 |

Independent verification rebuilt equity from the stored candles and returned fills at every bar, with maximum disagreement below `2e-12` USD. Final reconciliation error was `1.36e-11` USD. Both requests returned identical results. Observed local timings were 0.82 s for an uncached API execution and 0.40 s for the persisted repeat. These are one local measurement and depend on dataset and hardware.

Phase 2 uses these same manifests for the shared observed BTC/ETH clock. See [Historical Paper Replay](historical-paper.md) for the paired feed and strategy accounting.

Phase 3 uses the same two pinned observed manifests for four backtests, asset returns and the shared paper clock. See [dataset and comparison evidence](strategy-intelligence.md#actual-observed-acceptance).
