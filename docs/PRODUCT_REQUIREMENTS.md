# Guardian product requirements

**Authority:** This document records the user-approved scope correction for Carni-4 during Phase 0 on 2026-12-11. The requirements below describe the intended product. See [Development status](DEVELOPMENT_STATUS.md) for what exists, [System audit](CURRENT_SYSTEM_AUDIT.md) for verified evidence, [Target architecture](TARGET_ARCHITECTURE.md) for design decisions, and [Implementation plan](IMPLEMENTATION_PLAN.md) for delivery gates. Repository-wide engineering and safety rules are in [AGENTS.md](../AGENTS.md).

## Product purpose and users

Guardian connects Delta Exchange's Algo Marketplace and Trading Bot workflows for retail derivatives traders. A trader can discover a demonstration marketplace strategy, create a strategy of their own, run both on the same market feed, and see whether combining them concentrates portfolio risk. The hackathon marketplace is fictional. Name and label every listing as a demonstration strategy. Actual Delta commercial listings, account connection and exchange order submission are outside the demo scope.

Marketplace and Custom are both first-class origins in the same engine. Any eligible pair can be selected: Marketplace × Marketplace, Marketplace × Custom, Custom × Custom, or any two running strategies. Guardian also compares proposed strategy exposure against the current book and compares aggregate automated exposure with manually held derivatives. Origin is metadata throughout calculation and display. Imported histories are eligible for the measures their data supports.

## Product areas

| Area | Required workflow |
| --- | --- |
| **Algo Marketplace** | Browse four to six executable demonstration strategies. Inspect rules and computed historical simulated performance. Allocate paper capital, subscribe, start or stop, inspect positions, and open a Guardian comparison. |
| **Trading Bot** | Define an independent strategy with the structured builder, validate, backtest, run, pause or stop, inspect its last evaluation, latest signal and current positions, and open a Guardian comparison. |
| **Portfolio and Positions** | See running strategies, allocations, paper capital, positions, P&L and manual derivative exposure in account context. |
| **Guardian** | Compare an eligible pair, inspect a selectable portfolio correlation matrix, see shared economic exposures and stress behaviour, and preview portfolio changes. |

Keep existing R2 views and safety affordances available as these product areas are introduced. Four areas can contain multiple screens. The restored R2 navigation is the baseline.

## Strategy and execution contracts

- Use one versioned strategy entity for Marketplace, Custom, imported, backtested and running paper strategies. The logical fields are `strategy_id`, `name`, `source_type`, `instrument_ids`, `strategy_version`, `execution_rules`, `parameters`, `allocated_capital`, `execution_interval`, `execution_status`, `created_at`, `started_at`, `market_data_source` and `simulation_mode`. Map these to repository conventions.
- Maintain compatible attributed records for signals, orders, fills, positions, strategy equity, periodic returns, fees, funding payments and exposure snapshots. A version or run must identify its input data and execution policy.
- The Custom builder takes a strategy name, instrument, candle interval, indicator and parameters, entry/exit conditions, position size, capital allocation, and optional stop-loss/take-profit. Support EMA crossover, RSI mean reversion, Bollinger Bands and price breakout through validated data configuration. Arbitrary server-side strategy code is out of scope.
- The lifecycle is Draft → Validated → Backtested → Ready → Running, with Paused and Stopped states. Running reflects actual evaluations and updates, with last evaluation time, latest signal, execution state and current positions visible. Specify legal transitions, pause behaviour and stop disposition of existing positions.
- Use a single execution sequence for both origins: normalized observation → indicators → rules → signal → validated order → simulated execution price → fees/spread/slippage/funding → position ledger → realized/unrealized P&L → equity → periodic returns → Guardian. Respect contract multipliers, fills/marks, expiry and time order. A signal on a completed candle can execute only at a subsequently available price. Reproduce historical runs given identical inputs and configuration.
- Inspect the demo strategies for reuse. Candidates for the fictional catalog include BTC EMA trend, BTC momentum, ETH trend, BTC Bollinger mean reversion, BTC short straddle or strangle, BTC protective put and BTC–ETH relative value. Choose four to six with verified inputs, real executable rules, sizing, documented costs and computed history. The named templates are possibilities. Options depend on evidence and model support.
- Validate timestamped imports of returns, equity or trades, track source and coverage, and expose only metrics that can be computed from those records. Signal-only inputs need explicit execution assumptions before performance correlation is possible. Allow for a future webhook/execution adapter without treating the existing Gate as a trade importer.

## Data and provenance

- Initial instruments are BTC and ETH linear perpetuals. Target five-minute OHLCV, 180 days (51,840 timestamps per complete instrument), UTC normalization, reproducible historical fetch/persistence and a live public Delta feed. Report actual coverage, source, observations, timestamps and gaps. Gaps remain explicit.
- BTC and ETH options are optional. Mark where options cannot be backtested. Model-derived prices require explicit model input and assumptions and a separate provenance label.
- Distinguish observed historical market data, observed live market data, historical simulated backtests, accumulated live paper performance, imported records, model-derived options values and synthetic stress/replay data. Prices received from an exchange and trades simulated against those prices are different records.
- Synthetic series are appropriate for deterministic tests, stress scenarios and offline demonstrations. Product evidence requires a legitimate observed-data path and uses real computed results. Put no fixture figures on screen as if computed for the current book.

## Comparison and risk

- Pairwise comparison shows Pearson and Spearman return correlation, rolling correlation, aligned returns, equity curves, overlap count, window and return frequency. Show shared instruments, directional and volatility overlap, and stress-period behaviour. Missing or inapplicable measures carry a reason and coverage.
- Historical comparison uses eligible backtests on compatible assumptions and aligned frequencies over the same market period. Live paper comparison uses accumulated returns of actually running strategies, with observed coverage and overlap counts. Keep these modes separate. An insufficient, undefined or unavailable result has explicit status.
- The matrix contains selected or running strategies, distinguishes origin visually, and opens the pair view from a cell. Show economic exposures even for pairs with weak or unavailable empirical relationship. Reuse and document the existing fingerprint and structural collision methods. Add no unsupported composite score or implied hedge claim.
- Preserve deterministic code for every risk number, scenario evidence, existing stale-state protections and MANUAL suggest-only behaviour. The default enforcement is suggest. Guardian actions are reduce-only, idempotent, reconcilable and blocked by kill. Normal paper strategy entries are simulated fills under separate policy. Everything in this product workflow is paper or advisory. The LLM may summarize structured numeric facts in a sentence. Keep the UI and README disclaimer.

## Mandatory end-to-end demo

1. Open **Algo Marketplace**, inspect a fictional executable strategy, and subscribe with paper capital.
2. Open **Trading Bot**, create an independent strategy, and backtest it.
3. Compare the two strategies and show their computed historical return correlation and overlap count.
4. Activate the custom strategy and show both algorithms evaluating the same market feed, with generated simulated orders, positions and P&L.
5. Open **Guardian**, analyze the pair, explain the measured or scenario-based economic overlap, and preview adding a third strategy.

All steps use consistent strategy IDs, backend run/portfolio state and visible provenance. Limited live history must be disclosed while the historical result remains available. Each slice includes unit, integration and frontend validation and must pass `make check`.
