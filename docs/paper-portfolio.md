# One paper portfolio

**Trade** places manual simulated BTCUSD and ETHUSD perpetual fills in the same paper account used by Marketplace and Trading Bot. **Guardian** reports the whole account’s expected shortfall, its scenario uncertainty and contributions by running instance and MANUAL. **Portfolio and Positions** includes the manual reserve, open positions and costs. **Replay Trade** retains the synthetic what-if workflow and the rest of the Synthetic Stress Lab remains available.

## Before and after the fill

1. Start a historical or live paper session in My Strategies. A complete finalized BTC/ETH candle pair provides the account mark.
2. Check a whole-contract order in Trade. The preview uses the same current positions and exact scenario rows for both ES95 estimates. The server pins the result to the current session, candle cursor, fill revisions and free capital.
3. Submit the reviewed order. The server checks the pin, kill switch and affordability again under the ledger write transaction. Retrying the same key and payload returns the original receipt. The next Guardian read sees the order's effect without waiting for another candle. Strategy fills update the same read through their existing transactional marks.

The manual simulator uses the last finalized candle’s close and the existing default fee and adverse slippage model. It supports buying and reducing manual positions, with no shorting, leverage or automatic reductions. Positions reserve their cost basis out of the same free paper cash used for strategy allocations. A sell realizes the difference from the weighted average entry, releases the corresponding reserve, and debits its fee. Account equity is free cash plus marked strategy equity plus marked manual equity. Market receipts retain the candle timestamp and actual recording time. A stale or disconnected live feed blocks fresh manual orders. Changing the market session requires closing existing manual and strategy positions first.

The risk adapter uses real observed candles for valuation and the frozen risk package’s seeded synthetic scenario history, bootstrap, stress-weighted draws and deterministic grid. This supplies a labelled hypothetical two-day ES check even when a live session has just started. It never feeds synthetic replay positions or marks into the account. The policy passes a fixed budget of 5% of initial paper capital, so a trade cannot raise its own risk limit. A risk-increasing order above that budget requires explicit confirmation. Guardian reports paper exposure and advice without submitting exchange orders. The statistical comparison screens still keep separately aligned histories for strategy returns.

## HTTP and persistence

- `GET /paper-portfolio/risk` reads the current account, mark, portfolio revision and ES report from one SQLite read snapshot. For stale live data the report retains its as-of time and the quote is marked unavailable. Before the first finalized candle the report is null.
- `POST /paper-portfolio/preflight` takes `{symbol, side, contracts}` and returns the revision, two ES values, their dollar difference, an eligible percentage, the model fill price and the fee.
- `POST /paper-portfolio/orders` additionally takes `snapshot_id`, `idempotency_key` and optional `confirm_override`. `GET /paper-portfolio/orders` returns the most recent recorded manual fills. The unified manual tables live in the existing historical/live paper SQLite file. Legacy `/paper-orders` remains specific to synthetic what-ifs and is excluded from these totals.
