# Guardian risk workspace

## Audit

The paper execution engine applies each observed candle in order, fills eligible orders at the next open, marks the resulting book at the close and evaluates strategy rules. The market, positions and fills share one SQLite ledger. The previous overview used an on-demand backtest over the seven-day recording prefix. Advanced comparison defaults to saved backtest runs and can also use accumulated paper marks or asset returns. The on-demand runs were never saved in the backtest registry, so 167 valid prefix hours did not imply that eligible series existed in the other source.

The new overview derives current metrics and activity from the shared ledger. It reads prices, exposures, risk contributions and account marks in one transaction. Historical pair analytics still runs on the seven-day prefix. It uses contiguous UTC hourly aggregation, intersects timestamps, and requires at least 30 paired returns. Advanced Analytics exposes the same historical source with Pearson or Spearman and a configurable rolling window. The existing comparison component retains separate access to accumulated paper marks and asset returns.

## Models and actions

- Gross exposure sums absolute marked notionals. Net directional exposure sums signed marked notionals. Drawdown compares equity with the session high-water mark. Tail loss comes from the existing seeded scenario engine. Its expected-shortfall calculation and defaults are unchanged.
- The fixed-position shock multiplies signed dollar notional by a selected fractional move. Other assets stay fixed. Historical stress replay runs the activated strategy configurations on the observed sequence through the selected day, allowing positions to carry into that day. Replay applies fees and slippage. Funding is excluded. The simulated continuation beyond the recording is excluded from these historical analyses.
- Activation shows a conditional target-sized entry, scenario comparisons and correlations from aligned historical strategy simulations. Historical portfolio volatility is the sample standard deviation of contiguous portfolio hourly returns, with unallocated capital held as cash. Manual exposure is included in current-position calculations and excluded from the historical strategy-only estimate.
- Mitigation previews compare whole-lot trims and closes, showing costs at current marks and tail loss under shared scenarios. Approval revalidates the book revision, honors the kill switch, executes only reduce-only sales, reconciles fills before commit and pauses the affected strategies. This profile supports long/flat BTC and ETH perpetuals. Hedging orders, changing a running strategy's capital and configurable Guardian risk-limit overrides are outside the implemented scope.
- The activity timeline reads recorded activations, paper fills and executed Guardian reductions. Concentration and collision findings are computed from the current book. They are visible as observations and are not persisted as alerts.

## Repeat the demo

Use a fresh paper ledger and pause the market before activating the two strategies. Select **BTC Channel Breakout**, set lookback to 2 in Advanced parameters and allocate USD 10,000. Build a BTC bot from the default RSI template and allocate USD 10,000. Review both previews, activate them and resume at 10×. In Guardian, use **Strategy Intelligence → Exposure flow** after both BTC positions open. Switch to **Relationships** and select their relationship for the 167-hour comparison. Apply a 10% BTC decline in **Market Scenarios**, then compare trim and close. A trim approval should generate one paper sale per eligible strategy and update the overview after the next candle.

A local verification run measured 0.594 Pearson correlation on the seven-day historical prefix. Both strategies entered BTC positions through their rules, and the fixed 10% shock produced an estimated USD 486.16 loss. The trim approval filled two sells. Two-day tail loss moved from USD 355.61 to USD 179.95 at the new market mark. The replay timing and results depend on the activation cursor.

## Guardian V3 checkpoint · 13 December 2026

Insights opens with the largest shared asset and direction, the marked dollars involved and their share of account equity. Select Strategy Intelligence to follow positions into their exposures. Ribbon widths use absolute marked dollars on a common scale. Long and short exposures have different destinations. Select either end to isolate contributors. Relationships uses allocated capital for node size and historical return correlation for edges. Heatmap cells and Pro pair details use the same historical series. The mode preference survives navigation and reloads.

Market Scenarios applies correction, crash, rally or a custom move to fixed positions. With an active reduction preview it applies exactly the same move to the projected remaining contracts. Scenario comparisons require a matching book revision, preserve manual positions, and exclude execution costs. Historical replay evaluates trading rules through an observed day and is labelled separately.

Intervention cards use read-only, whole-contract proposals from the paper risk service. Cards show affected strategies, before and after gross exposure, remaining expected shortfall and estimated execution costs. Opening a card explicitly freezes the replay clock. Approval rechecks the revision and kill switch, then reconciles reduce-only simulated fills. The receipt stores measured post-fill risk and gross exposure in the same transaction as the fills, including on an idempotent retry.

### Calculation and presentation corrections

- Allocation previously scaled each bar to the largest bucket. The stack now divides every slice by the sum of allocated capital, manual reserves and available cash. This is a capital breakdown. Exposure relative to equity uses current marked equity as its denominator.
- Exposure similarity alone did not show the money at risk. The observation identifies the largest group of contributors on the same side. Budget warnings use estimated tail loss relative to the portfolio limit. Historical correlation is displayed separately.
- Strategy contributions to tail loss use positive values for losses. Fixed-position shock P&L uses negative values for losses and appears in Market Scenarios. These measures have different horizons.
- The receipt previously exposed a fill count without the measured post-fill portfolio. Projection and realized execution now have separate labels and timestamps are taken from the replay.

### Browser verification on an isolated paper ledger

BTC Channel Breakout and BTC RSI demo each held 11 contracts. The flow showed USD 1,392.52 of combined long BTC exposure, or 2.8% of equity. The Pro matrix had 167 paired hourly returns. A trim preview estimated USD 55.56 remaining two-day tail loss from USD 101.86. Under an immediate 10% BTC decline the proposed book showed USD 75.96 of estimated loss before costs. Two simulated sell fills left six contracts in each strategy. The next mark produced USD 55.71 measured tail loss and USD 761.67 gross exposure. These observations describe one replay run.

### Scope and verification

The release reuses the synchronized paper ledger, account marks, tail-loss engine, historical return comparisons, fixed-position shock function, and verified execution path. New regression coverage checks signed grouping, portfolio revision checks, feasible options, identical shocks, actual post-fill values and receipt retries. The timeline groups recorded ledger events by market timestamp and exposes full recorded activity. Findings that were never stored cannot be reconstructed as historical alerts. Current automated strategies support long/flat BTC and ETH perpetuals. Hedges and capital transfers are outside the execution model. Funding is excluded.
