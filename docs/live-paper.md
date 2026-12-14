# Live Paper Trading

## Run locally

1. Start the backend with `GUARDIAN_LIVE_PAPER_ENABLED=true make api` and the frontend with `make web`. The backend uses the existing paper SQLite file. The flag is independent of `GUARDIAN_MODE` and exchange credentials.
2. Open **My Strategies**, then select **Start live paper session**. Subscribe to a Marketplace algorithm or activate a published Trading Bot version against the current session. The former is started in **My Strategies** after subscription.
3. Watch the last finalized close and the feed state. **Portfolio and Positions** shows simulated balances and positions. **Guardian → Live Paper Session Comparison** only accepts live instances and requires aligned returns from the same session. Short or constant series show why correlation is unavailable.
4. To return to Historical Paper Replay, stop strategies and close retained positions before replacing the current session. Archived live returns remain available. Restarting the enabled API resumes live recovery at the persisted cursor. Historical playback restart remains paused.

Public market data and modelled execution have separate provenance. This mode supports BTCUSD and ETHUSD USD-settled linear perpetuals and forms one shared five-minute clock. It uses the configured fee and slippage models. Funding, exchange margin, liquidation and order routing are outside this paper model.

## Finalization and restart

- The unauthenticated India `candlestick_5m` WebSocket sends mutable updates. The actual feed supplied `cst` for the bucket open and `ts` for the publish time, both in UTC microseconds. A new bucket on **both** instruments establishes a shared upper bound. No update payload OHLC is used for strategy decisions. [Delta India candlestick documentation](https://docs.delta.exchange/#candlesticks)
- The worker requests only half-open UTC intervals before that bound and waits at least five seconds after the close boundary. `/v2/history/candles` must supply valid traded OHLC at the exact grid keys. Reversed rows and identical duplicates are accepted. A conflicting duplicate, invalid price, or missing member of a pair holds the stream at that interval. An admitted candle is immutable for that session. [Delta India historical candle documentation](https://docs.delta.exchange/#get-historical-ohlc-candles)
- A stalled or disconnected socket reconnects after five seconds. Each connection must obtain fresh updates for both symbols. REST then recovers the contiguous prefix from the durable cursor, at most 120 pairs per request cycle. A temporary gap can recover on a later read. Every admitted pair, mark, new intent, fill and cursor update commits under one SQLite write lock. Stale results with a mismatched session or cursor are discarded, and the existing `(instance_id, order_id)` fill key rejects a duplicate insert.
- Recovered older bars rebuild indicator state and marks. They can settle previously recorded intents at their eligible price, but they cannot create a new decision retroactively. New decisions require the newest fully confirmed candle and must be recorded within 60 seconds of its close. An instance starts receiving marks at its first full bucket after activation, even if older candles are still being recovered.
- A live decision or user-requested simulated close is recorded at receipt time. Its earliest eligible open is the first five-minute boundary strictly after receipt. The fill can be booked when the candle containing that open is finalized. Records distinguish the decision close, eligible open, and actual recording time. Session outages can delay marks and booking, and the simulated open is not a quote or a guarantee of exchange execution.

## Verification

`uv run python scripts/check_live_paper.py --timeout 45` runs an opt-in public check in a temporary directory. It seeds a cursor one completed interval behind the live clock to test recovery quickly. Every recovered price comes from Delta. The 2026-12-11 check admitted one aligned pair through **16:00 UTC (21:30 IST)** and reached Connected in **6.473 s**. The validated closes were **46,684.0 BTCUSD** and **1,438.65 ETHUSD**. The public smoke did not run a strategy. Deterministic fixture tests exercise both strategy origins, socket disconnect/reconnect, missing and out-of-order updates, restart, concurrent recovery, causal simulated fills, strategy close and ledger reconciliation.

## Live workspace

Set `GUARDIAN_LIVE_WORKSPACE=true` to open on **Live Market**. Use a dedicated
paper DB (`GUARDIAN_HISTORICAL_PAPER_DB_PATH`) and desk DB (`GUARDIAN_DB_PATH`)
for the live workspace. The default profile still opens the recorded demo.
Connect once from Live Market. A new session requests up to three hours of
finalized five-minute bars to populate the charts. Older bars cannot create
retroactive strategy orders. Each synchronized chart close comes from the
same transaction that commits portfolio marks and advances the paper clock.

- BTCUSD and ETHUSD support Marketplace, custom and manual simulated execution.
  SOLUSD and XRPUSD are chart-only until the scenario model supports their
  price factors. All four feeds must advance before the clock commits a bar.
- Marketplace and published custom bot fit use the current book and the same
  scenario set before and after a hypothetical entry. A historical backtest
  remains separate. A rule's simulated orders follow its own entry and exit
  conditions after activation.
- My Algorithms and Guardian read the same ledger. Guardian uses actual
  paper-strategy returns for correlation, requires a common window, and
  measures concentration from the current gross book. Its tail loss uses
  simulated shock scenarios applied to the actual current positions.
- Live reduction suggestions are advisory. The kill switch suppresses new
  live strategy orders and cancels pending ones on the next committed bar.
  During a feed gap, orders that require a fresh mark remain blocked.
- `uv run python scripts/check_live_paper.py --workspace --timeout 55` checks
  the four public feeds with a disposable ledger.
