# Guardian target architecture

**Status:** Observed history, batch backtests, Marketplace and Custom paper execution, and observed-market strategy comparison are implemented. Phase 4 adds opt-in public live paper execution with gap recovery. Derivatives portfolio integration remains planned. See [the implementation plan](IMPLEMENTATION_PLAN.md). The R2 baseline and product requirements are in the [audit](CURRENT_SYSTEM_AUDIT.md) and [product requirements](PRODUCT_REQUIREMENTS.md).

## Implemented in Phase 1

- `guardian_delta.history` is the public HTTP transport. `guardian_api.market_data` validates the observations and saves immutable finalized rows and coverage manifests in a separate SQLite WAL file. The Phase 1 CLI owns historical ingestion. The Phase 4 runtime uses the same read-only transport solely when live paper is enabled and used.
- The pure AlphaTrend rule, engine and accounting live in `guardian_api.backtest`. A run-owned strategy spec and evaluator support shared processing future Marketplace and Custom rules can use. `guardian_api.marketplace` persists gzip-encoded canonical run payloads keyed by strategy, data and execution configuration. Dataset and run records survive process restart.
- The existing browser shell adds Marketplace and calls its local endpoints for run input, actual metrics, sampled equity and trades. Full five-minute normalized returns remain callable for Guardian. [Data, methods and measured results](market-data.md) · [API contract](api.md#phase-1-marketplace-and-backtests).

## Runtime boundaries

Keep the FastAPI and React applications, the current Python workspace and local SQLite initially. Use `packages/delta` for exchange-facing adapters and `packages/risk` for deterministic calculations. Keep the frozen `packages/sim` replay running behind its current API and data types. Design the new services as testable Python modules in the existing repo. Choose their final location with Slice 1 once shared contracts are concrete.

| Boundary | Owns | Interface |
| --- | --- | --- |
| Delta adapter | Regional REST backfill, public WS subscriptions, product metadata, retry/reconnect | Raw exchange observations and metadata, with no private credentials required for the demo |
| Canonical market store | UTC bar keys, source/interval/time semantics, deduplication, gap checks, raw and normalized artifact digests | Pinned bounded history for backtests, committed bars for paper workers |
| Strategy registry and rule evaluator | Immutable versions, origin metadata, validated templates, lifecycle, subscriptions and allocation | Typed configuration and deterministic signal given version and past observations |
| Paper execution and accounting | Causal fill simulation, positions, fees/funding, P&L/equity/returns and recovery | One attributed event ledger for Marketplace and Custom, partitioned by account, mode and run |
| Guardian analysis | Response schema, aligned series, risk context and comparisons | Versioned return series and as-of exposure snapshots in, deterministic metrics out |
| React workflows | Marketplace, Trading Bot, Portfolio and Positions, Guardian | Shared backend IDs, existing safety UX and explicit provenance |

Phase 1 keeps the manifest and normalized observations together in the separate SQLite WAL file. SQLite remains the authority for strategy state, run IDs, transactional execution events and paper positions. Start with one owner of the live paper event loop, sequential processing per instrument and explicit restart cursors. Use the existing API/event patterns where their semantics fit. Establish performance and concurrency limits from measured use before adding infrastructure.

## Data contract

- Use stable instrument IDs scoped to provider and environment. Store symbol, instrument kind, base/quote/settlement units, multiplier, price tick, lot, expiry if any, and observation time of metadata. Quantities use explicit contracts versus underlying units. Keep market-trade candles, mark observations, funding and model marks distinct.
- A canonical bar identifies provider, environment, instrument, interval, UTC open and close boundaries, OHLCV, observation/ingest times, finalization status and provenance. A historical manifest identifies the request bounds, adapter/schema versions, requests/chunks, gaps and duplicates and raw/normalized checksums. Use half-open ranges. Show last committed bar and staleness for live.
- For paper trading, accept updates into staging until closure can be confirmed. Verify exchange timestamp and units first. Reconnect by reconciling a small REST window, then process only once. A missing decision/fill bar delays or rejects execution according to the documented rule and appears in coverage. Keep historical and live store streams labelled even when symbols overlap.
- A run pins data manifest, strategy version, parameters, capital, instrument metadata, time range, fill/funding policy version and seed if needed. Append simulation events with event and decision timestamps. API IDs and references keep dataset/provenance visible through paper fills, series and comparisons.

## Execution and accounting assumptions to implement and validate

1. Evaluate only after close and successful indicator warm-up. For the first market-order policy, the next contiguous bar open is the next eligible price, adjusted for side-specific spread/slippage. In the live path, use it only if it was available after the decision. Otherwise use the next eligible observation. A future append must leave all earlier signals and filled outcomes unchanged.
2. Record costs as separate events or fields and reconcile cash, quantities and equity. For a linear perp, price P&L is signed contracts × multiplier × price change. Track realized P&L on reductions using the published basis policy and unrealized P&L at the published mark. Margin, liquidation and portfolio collateral require explicit support before being represented as modelled. Use bounded paper sizing/capital policy for the demo.
3. Keep fee rate, spread/slippage, report frequency and funding versioned as methodology. Verify Delta funding source and timestamp conventions before claiming funding coverage. If funding inputs are unavailable, persist that status and prominently label the run as excluding funding. Comparisons must disclose compatible methodology. Specify deterministic conservative precedence for ambiguous within-bar stop/target touches before enabling them. Test expiry and settlement before admitting options. If option observations are missing, label model-derived marks and assumptions or leave the option path unavailable.
4. Calculate marked equity from initial paper allocation and cumulative financial events. For consecutive aligned valuation times with positive equity and no external flow inside the span, periodic simple return is `E_t / E_(t-1) - 1`. Segment subscriptions and changes in paper capital or account for flows explicitly before comparing returns. Retain genuine observed flat periods with valid capital as zero returns under the primary comparison policy. Exclude missing valuations, incompatible windows and unobserved time. An active-only diagnostic, if introduced, needs its own policy and count.
5. Keep the new shared strategy paper book, the legacy R2 manual what-if `paper_orders` ledger, the frozen replay and Guardian reduction receipts in distinct namespaces. The new portfolio may include explicit, attributed manual derivatives positions. MANUAL remains suggest-only. Never use a legacy what-if or an intervention receipt as a fill in the new book.

## Quantitative interfaces and safety

For historical comparisons, intersect eligible UTC return intervals under compatible frequency, valuation and cost conventions. Fit indicators on earlier observations only. For live paper comparisons, also intersect separate run coverage and last committed state. Compute Pearson on aligned returns and Spearman as Pearson on average ranks for ties. Rolling windows use the same alignment and an explicit count. A proposed initial policy is to require at least 30 aligned observations per displayed statistic and to show the frequency, wall-clock coverage and any stress sample separately. Lock window/frequency thresholds before evaluating a pair. Return undefined/constant, missing and insufficient as explicit statuses. Never forward-fill returns or combine historical backtest rows and live paper rows. Imported positions and volatility information remain unavailable unless the records support them.

Map the current account snapshot into the existing scenario P&L and exposure interfaces for supported positions. Maintain separate provenance for observed returns and modeled economic overlap. Show signed per-instrument direction and units, short/long vol where applicable, scenario regime counts and raw methodology for any reused collision components. A vanilla-perp-only book can have zero option vega and material directional or tail risk. Build portfolio what-ifs from one immutable snapshot/as-of time, set of scenarios and budget. Show risk horizon, sample coverage, baseline size caveats and model limitations. Preserve the path-dependence caveat for trend strategies, and keep retrospective shock replay separate from current decision inputs.

Make state-changing paper requests idempotent and atomically update order/fill state and audit/event cursor. Reconcile existing positions and pending intent on restart. Retain kill, stale inputs, suggest-mode, reduce-only Guardian actions and explicit authorizations. Only the public data adapter has exchange network access in the demo. No exchange order path is wired into demo execution. AI wording uses structured verified results with deterministic fallback. Keep the offline replay a separate supported mode and preserve existing tests.

## Phase 2 implemented boundaries

**Registry and lifecycle.** `strategy_registry.resolve` creates independent versioned rules for each caller. The immutable definition snapshot is stored in `paper_definitions`. An instance checkpoint and its subscription never share mutable state with a batch run.

```mermaid
flowchart LR
  Catalog["Marketplace registry and versioned definitions"] --> Batch["Historical backtest"]
  Catalog --> Subscription["Subscription and capital reservation"]
  Subscription --> Instance["Attributed strategy instance"]
  Batch --> BatchSeries["Batch return series"]
  Instance --> PaperSeries["Historical paper return series"]
  Custom["Future custom Trading Bot registry"] -.-> Instance
  BatchSeries -.-> Compare["Future Guardian comparison"]
  PaperSeries -.-> Compare
```

```mermaid
stateDiagram-v2
  [*] --> Subscribed
  Subscribed --> Running: Start on active session
  Running --> Paused: Cancel pending strategy order
  Paused --> Running: Resume
  Running --> Stopped: Retain exposure or release flat cash
  Paused --> Stopped: Retain exposure or release flat cash
  Stopped --> Stopping: Explicit close if a candle remains
  Running --> Stopping: Explicit close at next eligible open
  Stopping --> Stopped: Closing fill or retained rejection
```

**Shared replay and runner.** `PaperDesk.advance` validates the paired time grid and applies all effects inside a SQLite transaction. The frozen legacy replay runs on unrelated state.

```mermaid
flowchart TD
  Imported["Observed Delta BTC and ETH manifests"] --> Align["Align finalized UTC observations"]
  Align --> Cursor["Shared forward-only session cursor"]
  Cursor --> Fill["Execute previously pending order at this open"]
  Fill --> Mark["Mark close, realized and unrealized P&L"]
  Mark --> Decide["Update indicator and queue eligible signal"]
  Decide --> Save["Persist checkpoint, order, fill and strategy mark"]
  Save --> Cursor
  Model["Synthetic presets and captured risk ticks"] --> Legacy["Legacy Guardian desk and paper what-if ledger"]
```

**Account and return observations.** The paper ledger owns the equity history. Internal allocations move cash between parts of one account. Tagged historical returns remain usable by the future shared Marketplace/Custom analysis path.

```mermaid
flowchart LR
  Cash["Unallocated cash"] --> Allocate["Reserve strategy capital"]
  Allocate --> Positions["Attributed positions, fills and fees"]
  Positions --> Strat["Instance equity at each close"]
  Strat --> Account["Unallocated cash plus unreleased strategy equity"]
  Strat --> Series["Five-minute flow-adjusted strategy returns"]
  Account --> Snapshot["Persist account marks"]
  Strat --> Release["Release cash once when stopped and flat"]
  Release --> Cash
  Series -.-> Future["Future Trading Bot and Guardian integration"]
```

See [paper execution methodology and measured replay](historical-paper.md).

## Phase 3 implemented boundaries

The observed-market path now uses versioned internal Trading Bot definitions, common historical execution, and a separate quantitative comparison service. See [Phase 3 diagrams and methodology](strategy-intelligence.md#implemented-architecture-diagrams). Only the additive `guardian_risk.return_comparison` module is new in the risk package. Legacy risk and replay formulas are unchanged.

## Phase 4 implemented boundaries

`guardian_delta.live` monitors public candle progress. `guardian_api.live_paper.LiveFeed` obtains the confirmed five-minute REST pairs and recovers missing ranges. `PaperDesk.commit_live` applies the shared evaluator and commits the normalized candles, signals, orders, fills, account marks and cursor in one transaction. The historical clock and live worker cannot drive the same session. `/intelligence` identifies live and historical paper as separate modes and reuses the existing statistical implementation. [Live timing, persistence, and verification](live-paper.md)
