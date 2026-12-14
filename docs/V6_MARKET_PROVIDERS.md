# Guardian V6 market providers

Guardian V5.1 at `6a963c7` is the baseline. The existing rehearsal command still prepares the identical-momentum account. The new `--distinct` option uses the default BTC Channel Breakout and BTC EMA crossover rules. Both paths advance the original recording through normal strategy evaluation.

```bash
uv run python scripts/rehearse_guardian.py /tmp/guardian-momentum
uv run python scripts/rehearse_guardian.py --distinct /tmp/guardian-breakout-ema
```

The V5.1 regression runs with the live provider enabled. It verifies two 40-contract entries, $4,964.92 gross exposure, 1.00 historical correlation, $363.17 initial expected shortfall, and $181.59 projected after a 50% reduction. It verifies two 20-contract reductions, $2,474.38 marked gross exposure, $180.99 post-fill expected shortfall, approximately $1.74 in costs, and a matching audit. A fixed −10% BTC shock loses less after the cut. A +10% shock gains less. Both previews use the same snapshot and preserve its revision.

On the distinct rehearsal, the recorded session reached overlap at 2026-11-20 07:00 UTC, with 40 BTC contracts from each strategy and $4,962 gross exposure. The strategies entered under channel breakout and EMA crossover rules.

## Live and replay

Enable the market experience and live workspace with `GUARDIAN_MARKET_EXPERIENCE=true` and `GUARDIAN_LIVE_WORKSPACE=true`. In Markets, select **Live market** then **Connect live market**. The UI reads finalized five-minute candles for BTC, ETH, SOL and XRP, subject to contiguous candles for all enabled symbols. Published candle boundaries come from the public websocket. The existing provider backfills through public REST and deduplicates writes by session and candle.

Historical and live execution consume the same normalized closed-candle event type. Each carries its own session ID and source. The live ledger gets the historical ledger’s filename with a `-live` suffix before its extension. The persistent environment selector opens a separate page and query cache for each account. In Live Delta India, Marketplace, custom bots, manual orders, positions and Guardian risk requests use the live ledger under `/live`. Settings and the kill switch apply to the desk. The public socket supplies timestamped trades, ticker marks and quotes, forming candle volume and funding when published. The quote panel refreshes once per second. The simulated execution ledger and its preflight use finalized five-minute bars. My strategies and Guardian also show a read-only valuation from fresh exchange marks, including equity, open P&L, gross exposure and ES95. Its identifier includes the ledger revision and the timestamps and values of the marks for held instruments. Missing marks or a stale feed suppress the valuation. An intrabar trade is an observation and cannot trigger a closed-candle strategy. All executions are simulated.

## Offline library

The library uses 288 finalized five-minute BTCUSD candles per UTC day. It packages three additional public Delta India downloads in `delta-event-days.json`, with source and event references. The other three days come from the existing V5.1 recording. The displayed return compares the first open with the final close.

| Regime | Window selection and attribution |
|---|---|
| Systemic selloff | 7 April 2025, the tariff-related cross-market selloff. [Reuters coverage](https://www.investing.com/news/economy-news/global-markets-are-in-meltdown-heres-how-it-looks-in-charts-3971795) |
| Cryptocurrency liquidation | 10 October 2025 UTC, the crypto liquidation cascade. [CoinDesk coverage](https://www.coindesk.com/markets/2025/10/10/bitcoin-crashes-below-usd110k-cryptos-in-freefall-on-further-trump-tariff-on-china) |
| Macroeconomic announcement | 17 September 2025 UTC, covering the 18:00 UTC FOMC statement. [Federal Reserve statement](https://www.federalreserve.gov/newsevents/pressreleases/monetary20250917a.htm) |
| Bullish trend | Highest daily return in the bundled recording. |
| Sideways consolidation | Smallest high–low range relative to the opening price, excluding the bullish window. |
| Volatile swing | Largest relative range minus absolute daily return, excluding the two selected windows. |

Event references establish timing and context. The indicators describe these windows only. The historical library currently presents recorded price charts.

## Performance

The three V5.1 desktop Chrome Insights runs were sequential with populated books, 61 seconds per speed. Layout-shift sums were 0.00465 at 1×, 0.01396 at 5× and 0.01629 at 10×, with zero long tasks. The earlier 9,217 ms task did not recur in these sessions.

V6 caches historical strategy samples by immutable strategy version and canonical configuration, with a bounded cache on each replay desk. The Overview links to intervention review without requesting new reduction estimates on each changing mark. The existing snapshot validity checks continue to gate actual approvals. Historical correlation remains tied to recorded evidence and configuration.

The populated desktop Live Market benchmark ran for 61 seconds after startup with one simulated BTC contract. The layout-shift sum was 0, Chrome recorded zero long tasks, and the active candlestick canvas retained its identity as the last trade changed. This sample covers the live chart, not every device or screen.

Delta’s published terms apply its public-reuse restrictions to API data. Public redistribution of recordings requires a separate permission check for the hackathon. [Delta Exchange terms of use](https://www.delta.exchange/terms-of-use)

Not financial advice.

## Data boundaries and local verification

Set `GUARDIAN_RECORDINGS_DIR` to a private directory containing `delta-5m.json.gz` and, optionally, `delta-event-days.json` for local replay and verification. The checked-in tree and Docker build context exclude these recordings. This branch’s older commits still contain Delta recordings. A public repository must start from a clean snapshot of the current tree without those ancestors. The Render build defaults to public mode, which never reads the Delta recordings or connects the Delta socket unless distribution authorization is explicitly configured. Local development can still use both. The data-free configuration uses a deterministic, explicitly simulated fallback.

Set `GUARDIAN_REUSABLE_SCENARIOS` to a JSON file with source and license URLs and an items array to add cleared historical data to a public instance. Each item supplies UTC start/end, label, category, BTCUSD linear perpetual candle rows, and optionally verified product metadata. Rows follow `[UTC open seconds, open, high, low, close, volume]` at five-minute intervals for one UTC day. Without verified product metadata, the item is chart-only. No third-party historical file with verified public reuse rights is bundled.

The scenario library displays validated contiguous windows, a content checksum, close-to-close sample volatility, and drawdown from the opening price and subsequent closes. An isolated run warms the strategy on earlier candles in the selected window and advances using completed candles and next-open executions. It starts with the specified capital and has no write access to the regular trading ledger.

The scenario comparison uses overlap-only five-minute returns and suppresses Pearson estimates below 30 aligned observations or when either series is constant. It reports the sample count and the strategy's simulated P&L by window. These are window-specific summaries.

The ON/OFF experiment uses deterministic separate simulated executions on the same window. An explicit approval at a paused candle requests a rounded-down 50% reduction at the next open. The execution engine rejects a non-reducing or invalid-sized order. The response contains the decision and resulting order and fill, and compares the final equity and costs. This experiment uses one strategy and stores its decision, order and fills in the separate scenario experiment journal.

## V6.1 market lab

The explicit Synthetic Scenario Lab always selects the seeded fixture. The
Historical Library displays only recorded windows and routes users to the Lab
when none are available. The replay screen defaults to blind playback and
shows only the candles reached in the presentation clock. The API returns
the precomputed path for deterministic playback. Blind mode does not hide
future values from browser developer tools. Strategy evaluation remains
chronological and uses the existing next-open execution rules.

The pair table separates all aligned five-minute returns, including legitimate
flat zeros, from intervals when both strategies were already exposed. Joint
loss frequency is the count of aligned intervals where both returns were
negative divided by the number of aligned intervals. Reusable manifests can
supply aligned windows of up to 90 days.

The optional second built-in strategy divides starting capital equally.
The ON and OFF executions use the same rules and fee assumptions. An approved
portfolio trim requires concurrent exposure in both sleeves. The existing
fill engine preserves ordinary pending strategy orders and applies eligible
reductions at the next open. In the seeded strongest-up window at the first
fill-eligible collision, two 32-contract trims produced ending equity of
$20,415.44 against $20,816.85 unmanaged. Total simulated costs were $5.21
and $3.48 respectively.

Live candle finalization still waits for all configured symbols, including
watch-only instruments in the four-symbol mode. The lab currently supports
built-in BTC strategies, not published custom versions. Predeclared risk-limit
policies, licensing a public historical dataset, and a full performance
benchmark across V6.1 screens remain open.
