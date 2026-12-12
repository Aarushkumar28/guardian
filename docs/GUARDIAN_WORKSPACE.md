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

Use a fresh paper ledger and pause the market before activating the two strategies. Select **BTC Channel Breakout**, set lookback to 2 in Advanced parameters and allocate USD 10,000. Build a BTC bot from the default RSI template and allocate USD 10,000. Review both previews, activate them and resume at 10×. In Guardian, use **Current collisions** after both BTC positions open. Switch to **Historical returns** and select their relationship for the 167-hour comparison. Apply a 10% BTC decline in **Stress & Scenarios**, then compare trim and close. A trim approval should generate one paper sale per eligible strategy and update the overview after the next candle.

A local verification run measured 0.594 Pearson correlation on the seven-day historical prefix. Both strategies entered BTC positions through their rules, and the fixed 10% shock produced an estimated USD 486.16 loss. The trim approval filled two sells. Two-day tail loss moved from USD 355.61 to USD 179.95 at the new market mark. The replay timing and results depend on the activation cursor.
