# Phase 2 historical paper execution

## Discovery and execution

Algo Marketplace lists four fictional strategies with their latest calculated backtest, if available. Backtests, reserved paper capital and session performance have separate records. Open an algorithm to inspect it, backtest it, and subscribe with a chosen allocation and its own configuration. Then open **My Strategies**, create a Historical Paper Replay session using an overlapping pair of finalized BTCUSD and ETHUSD datasets, and start the subscribed instances. Use Play, Pause, playback speed, Step forward, or Advance one day. The market clock is shown in UTC. **Portfolio and Positions** shows the actual account and attributed positions.

The Marketplace can report a backtest before a subscription exists. A subscription creates a fresh strategy instance with its allocated capital. A new session preserves earlier records. The account has a single current session. Replacing it requires the earlier session to be paused or complete and all previously bound subscriptions released. A stopped retained position therefore blocks replacement until it can be closed through a remaining eligible observation. If the window already ended, the open exposure remains pinned to the last mark for inspection. Choose a window with enough room for any planned closing fill.

## Indicator and fill rules

All listings are version 1.0.0, linear USD-settled perpetuals at five-minute frequency, long/flat, one position per instance. Default allocations are 25% of strategy equity. Fees are 5 bps per fill and adverse slippage is 2 bps plus exchange-tick rounding. Rules and defaults were fixed before observing the Phase 2 results.

| Listing | Indicator and warm-up | Entry and exit |
| --- | --- | --- |
| AlphaTrend BTC and AlphaTrend ETH | EMA 20 and EMA 50. Each seeds with its first N-close mean and then uses `2/(N+1)` as the update weight. The first EMA pair seeds the spread. | Buy on a strict upward crossover while flat. Sell on a strict downward crossover while long. |
| BTC Momentum | `C_t / C_(t-12) - 1`. The first value uses 13 closes and seeds the crossover. | Buy on a cross above +1%. Sell on a cross below 0%. Both thresholds and the lookback are configurable. |
| BTC Mean Reversion | Twenty finalized closes. Lower band is the arithmetic mean minus two population standard deviations. The first valid pair of gaps seeds crossover state. A zero-width band clears that state and produces no signal. | Buy when close crosses below the lower band. Sell when close crosses above the rolling mean. Window and band width are configurable. |

The same engine's `Execution.observe` processes the next-open fill, marks the current close, then evaluates the indicator and queues any new order. Financial outputs match batch and sequential mode with the same dataset, configuration, start, and lifecycle. The signal's decision candle open is strictly before the fill candle open. Its decision close equals the next candle boundary. Orders beyond the final candle stay unfilled. Prices are observed traded opens and closes, with the documented modeled adjustments. Positions round down to whole contracts constrained by available buying power, target notional and fees. Funding, exchange margin, liquidation, depth and real orders are outside the model.

## Shared clock, lifecycle and accounting

Startup recovers the last atomically committed cursor and indicator checkpoint. It pauses a previously playing session. A single playback worker advances paired finalized observations in market order. Speed changes waiting time and has no effect on bar order. Both manifest digests are checked at session creation. Each advance also checks both interval grids, so a gap rejects an entire requested batch without emitting partial orders, fills or balance updates. Manual Step requires the current session ID and expected cursor, plus a paused market. No historical backward seek is exposed.

- **Subscribed** reserves initial capital and waits for Start. Warm-up starts when the instance receives its first eligible session candle.
- **Running** evaluates closes while the market clock advances. A paused market clock suspends execution of all instances without changing their per-strategy lifecycle status.
- **Paused** cancels a pending strategy order. The same clock keeps marking open positions and updating indicators. The last *decision evaluation* timestamp stays fixed. Resuming updates rules from the current forward state. Past paused signals are never backfilled.
- **Stop and retain** cancels existing strategy orders and ends evaluations. Open exposure continues to be marked and its capital remains reserved.
- **Close at next open** explicitly queues one simulated close order. The next eligible open determines the fill and costs. Capital releases only after the strategy is flat. A flat stopped strategy releases its current cash once. A session's last close stops attached strategies and records any final pending strategy order as unfilled.

`paper_accounts` begins with $50,000 USD. Allocating capital moves it from unallocated into an instance, with no change in total equity. Open notional is quantity × multiplier × current traded mark and is separate from cash and allocated principal. Realized P&L uses entry and exit fill prices. Current instance equity is cash plus unrealized P&L. Aggregate equity is unallocated cash plus unreleased strategy equity. Its cross-check is initial capital + aggregate realized P&L + aggregate unrealized P&L − fees. Slippage is already in fill prices and is also reported as a component of transaction costs. Capital release moves the closing paid cash back into unallocated funds. Per-strategy records remain attributed even for two BTC instances.

Return observations are sampled at five-minute closes, with a null first return. For a strategy with previous positive equity `E_prev`, the normalized return is `(E_now - external_cash_flow) / E_prev - 1`. Phase 2 allows no transfer across an active instance, so its external flow is zero. Its initial allocation is a starting balance and its terminal internal release occurs outside its return sequence. The account equity series records end-of-bar balances. Allocations and releases are internal transfers and generate no account return.

## Persistence and boundaries

Observed candles, manifests, and historical batch backtests remain in `GUARDIAN_MARKET_DB_PATH`. The historical account uses a separate SQLite WAL file configurable with `GUARDIAN_HISTORICAL_PAPER_DB_PATH`. It defaults to `historical-paper.db` alongside the legacy desk DB. The app rejects a paper path shared with either other DB. Versioned definitions, subscriptions, instances and sessions have stable separate keys. The dedicated tables also preserve lifecycle events, per-order signals, order status, fill-by-order uniqueness, one strategy equity mark per instance and timestamp, and one account mark per session and timestamp. Foreign keys and SQLite write transactions protect allocation, cursor, indicator checkpoints and replays. An instance refuses to run if its saved version is unavailable. The legacy stress desk and prior manual paper ledger keep their own SQLite file and existing safety rules.

| Mode | Market | Execution and consumer |
| --- | --- | --- |
| Historical Backtest | Finalized observed Delta candles | Batch run and analysis in the listing detail. |
| Historical Paper Replay | Same imported observations, aligned in one session | Incremental execution and account state in My Strategies and Portfolio. |
| Synthetic Stress Lab | Model-generated BTC/ETH presets | Legacy Guardian risk desk, manual Trade and frozen safety workflow. |
| Live market paper | Planned public observations | Future runner. |

### Legacy Demo Controls verified in code

`ReplayBar` calls the existing `/replay/*` endpoints. A legacy tick is one six-hour synthetic observation, four ticks per calendar day. The slider range reflects observed stream ticks and current cursor. Exact tick and timestamp endpoints validate the full preset boundary. `Desk.control` persists seek, speed and playback changes and logs events. `Catalog.tick` returns the immutable cached observation or replays the deterministic state up to that tick. Seeking restores the frozen algorithm book for that cursor. Prior intervention and manual Trade records remain outside that book. Play advances one tick per wall-clock sleep at the configured ticks/sec. Preset selection edits the pending UI selection. Reset constructs a new persisted replay run with that preset and clears paused entries. Previous manual paper orders remain stored under their old run ID and disappear from the new run's filtered list.

The unchanged presets are Calm to Spike (70 synthetic days from January 5, 2026), Volmageddon 2018 and Covid March 2020 (45 synthetic days each), and Long Run (150 days, three scripted episodes). Each materialized tick builds scenario P&L and computes VaR/ES, confidence, coverage, contributions and budgets, ladder state and structural collisions. Replay empirical correlations use the completed tape and are not recomputed as a new live return on each display tick. Cached tick reads reuse frozen results. The legacy drawer appears only under the synthetic/Guardian workspace. Historical paper presents timestamps and forward controls with no preset or synthetic seek on Marketplace or My Strategies.

## Measured acceptance run

The two [Phase 1 observed manifests](market-data.md#observed-extraction) contain 51,840 rows per symbol. Full-window backtests, including configured costs but excluding funding, yielded:

| Listing | Return | Maximum drawdown | Fills | Run ID |
| --- | ---: | ---: | ---: | --- |
| AlphaTrend BTC | −20.11% | 21.56% | 1,050 | `bd87c04e4865dbd8d6ac78ee49e1211fc2148917aba099b9ae498ed8c83d4944` |
| AlphaTrend ETH | −17.14% | 20.37% | 1,044 | `75454741154cac5d81db4d9940b4f8d92f217190bb8a1b482bbb9a76576913f8` |
| BTC Momentum | −5.13% | 6.51% | 396 | `ec359af70aad217dfa1d535755b20a8360e44566ded3ae3e3572ffb29c802dc5` |
| BTC Mean Reversion | −29.82% | 30.03% | 1,933 | `28525a863cdb1bca51e63618ace606bd64d51dce66437ff20d095a4daf35c267` |

Historical paper acceptance used the first eight days of both tapes and advanced 655 paired candles from June 14 00:00 to June 16 06:35 UTC. It selected AlphaTrend BTC and ETH at $10,000 each and BTC Momentum at $5,000, then checked the first market evaluation, fills, account, pause, resume, retained stop, explicit close and application restart. All rules and cost defaults remained fixed. At the observed pause (June 14 08:50–09:20 UTC), BTC's held position changed from −$1.349 to −$6.631 unrealized while ETH continued evaluating. Inspecting the first subsequent held position after the selected advance gave 38 BTC contracts before the close request. A forward step filled the authorized simulated close. There were no further BTC trades or capital releases after startup recovery.

| Strategy | Status at checkpoint | Signals | Fills | Five-minute returns | Equity |
| --- | --- | ---: | ---: | ---: | ---: |
| AlphaTrend BTC | Stopped, cash released | 7 | 8 | 654 | $10,073.28 |
| AlphaTrend ETH | Enabled, market paused | 6 | 6 | 654 | $10,201.40 |
| BTC Momentum | Enabled, market paused | 4 | 4 | 654 | $5,006.32 |

The account reconciled to **$50,281.00** from $50,000 initial capital, $301.086 gross realized P&L, $0 unrealized P&L and $20.085599 fees, with zero residual in the stored check. Slippage and tick rounding were $8.23, already reflected in realized P&L. Unallocated cash was $35,073.28 and remaining allocated principal $15,000. The two enabled instances were flat at that checkpoint. Starting a fresh API lifespan against the same isolated market and paper files reproduced the cursor, account balances, order/fill history and returns exactly. This short acceptance interval verifies mechanics.
