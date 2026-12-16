# Unified market timeline

The restored baseline is `e9d11fa42e7076ac5e7effd126bea5ebe99975be`, the parent of V9 consolidation commit `2a27987`. The V9 recovery branch and the original working checkout are preserved.

Markets opens on the live Delta India feed when configured. Use **Rewind market** to inspect a historical clock, or use **Rehearse Portfolio** in My Strategies or Guardian to copy running and paused strategy definitions, published versions, configuration and allocated capital into a separate paper ledger. Paused strategies participate in the rehearsal. The paper account starts flat. Seven days of earlier closed candles warm the strategy indicators without writing orders. Existing risk settings still apply.

The replay uses finalized five-minute candles in a bounded UTC interval. It uses observed recordings when they cover the entire requested interval, and otherwise uses the existing Delta REST importer and incremental SQLite cache. A gap in executable BTC or ETH data prevents the session from starting. Historical SOL and XRP charts are available when the local archive covers the full window. The live feed independently continues collecting candles. A recorded event supplies the window and the server resolves aligned observations for the participating instruments.

Use **Watch Replay** to open the session paused, then Play, Step one candle, or change the speed. Fast Rehearsal uses the same engine in server-side batches. The progress clock and activity update without driving every candle through the browser. Guardian records expected shortfall and its risk level at six-hour UTC checkpoints and the closing candle. Select a risk checkpoint or equity loss in the timeline to recompute from the original input snapshot and pause at that time for inspection. An intervention changes the current branch of the rehearsal. Rewinding runs the original inputs again.

Historical portfolio relationships use aligned rehearsal marks up to the current cursor. Live portfolio relationships use the observed recording and active strategy definitions independently of live fills. Existing portfolio exposures and tail loss use the current ledger. Return to Live pauses a running rehearsal and opens the previous workspace on the live ledger. Connected Demo retains its original protected routes and execution checks. The rehearsal sub-application does not mount exchange endpoints.

Rehearsal sessions are local to one service process and expire on restart. Concurrent sessions are bounded. Recordings remain in their existing private mount. No deployment or exchange write is part of this local review.

## Local review

The browser walkthrough used the 6 December 2026 UTC recorded window and the live subscriptions BTC Momentum, BTC Channel Breakout and Timeline EMA. It observed 31 simulated fills, inspected a loss event on a newly paused replay and returned to the live Guardian workspace. A separate 30-day request loaded finalized Delta history from 16 November 2026 at 20:00 UTC through 16 December 2026 at 20:00 UTC. Direct SSH to the existing Mumbai presenter host timed out during this review, so the private exchange session could not be reverified.

## Shared interface correction

Markets, Marketplace, Trading Bot, My Strategies and Guardian use the same page components in live and replay. The live market adapter supplies exchange trades, finalized candles and the isolated live paper ledger to the shared views. The live Guardian routes share the replay calculation and presentation code. Live reduction quotes are advisory. The live router has no rehearsal clock controls or simulated reduction approval endpoint.

The apparent gross/net mismatch in the prior screenshot came from presentation timing. Both figures used the signed notionals from the same portfolio snapshot. Gross displayed an interpolated number while net updated immediately. Both exposure values now render together from the current snapshot. Gross remains the sum of absolute notionals, and net remains their signed sum.

Rehearsal completion retains open simulated positions and reports them separately from a manual stop. The completion summary separates candle-level equity losses, realized P&L, shared exposure and sampled modeled risk. Event review replays the original inputs to the selected candle and calculates a reduction from that paused ledger. The manual counterfactual tool remains available separately.

## Chart and Market Scenarios refinement

The package uses Lightweight Charts 5.x. The shared chart style specifies grid, spacing and UTC labels. Candles update in place, equity backtests share the multi-series line chart, and historical price lines retain their observed markers. Default line viewports include room around sparse data. Equity uses a 0.5% minimum total range around visible values, or a larger range when the observations require it. Fine scale restores normal autoscaling. Reset view and Return to latest are explicit. Equity ranges use existing marks only, with older overview history sampled and the most recent day preserved at full resolution. The live chart requests up to one day of retained five-minute context and offers 5m, 15m, 1H and 4H display intervals. Strategies continue to evaluate finalized five-minute candles. Historical charts may show preceding candles as context, and the rehearsal bar marks the start of active trading.

Guardian Insights now opens the recorded scenario library. It takes the running or paused portfolio, including captured configurations and saved versions, from the selected ledger. A completed rehearsal can also supply its original strategy selections. A scenario starts flat. Watch Replay and Analyze Scenario share the global replay bar and the existing bounded paper engine. Returning restores the saved workspace; a previously playing historical session remains paused. Pro retains existing manual stress tools. The scenario result uses the completed session's own marks and reports the existing point-in-time intervention preview; it does not compute a full-path with/without Guardian experiment.
