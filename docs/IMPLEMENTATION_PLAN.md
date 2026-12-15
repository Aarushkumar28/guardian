# Guardian implementation plan

Start later slices only on request. Phase 0 is the audit and planning checkpoint. Each slice is a separately reviewable, executable increment within Carni-4. Add failing tests for the new behaviour first, then make small implementation commits. Preserve the restored R2 workflows and frozen risk/replay regressions. Run `make check` on each completed slice and record the command, outcome, fixture provenance and measured outputs in [Development status](DEVELOPMENT_STATUS.md).

## Phase 0 — Baseline and scope

**Dependencies:** Restored R2 checkout, AGENTS.md, the master product brief and the supplied deck as supporting context.

**Acceptance:** Map existing code and data, verify Delta support for the proposed first use, reproduce baseline checks and selected quantitative examples, document gaps and design decisions, and publish the five Markdown documents. Application, risk, simulation, frontend, CI and runtime state are outside Phase 0 changes.

## Slice 1 — Observed history to one marketplace equity curve

**Checkpoint:** Implemented in Phase 1. See [development status](DEVELOPMENT_STATUS.md).

**Dependencies:** Phase 0. Public Delta India access for the acceptance run. Committed market adapter fixtures for reproducible CI without network.

**Deliverable:** A bounded historical ingest command for both selected perps, with timestamp/coverage validation, instrument metadata and persisted provenance. One versioned, fictional BTC-perp strategy evaluates those bars through the narrow shared backtest/fill/account path and appears with real computed simulated equity on one Marketplace detail view. Phase 1 implements the approved AlphaTrend BTC long-only EMA crossover defaults. The legacy D momentum fixture remains frozen. See [measured Slice 1 results](market-data.md).

**Acceptance:**

- Unit: half-open paging, UTC keys, source/units validation, shuffled and duplicate chunks, missing observations and malformed response handling. Re-ingest is idempotent for a pinned input. Template tests cover warm-up, entry and exit crossings and input prefix invariance. Accounting test reconciles position flips, signed multiplier P&L, fees and marked equity. Active funding support requires verified inputs and settlement; otherwise the run is explicitly labelled funding excluded.
- Integration: ingest a pinned reproducible historical window with a persisted manifest and reported coverage for BTC and ETH. A deterministic fixture can replay the same API contracts offline. An end-to-end test proves no same-close/backdated fill and matches an independent hand-calculated equity ledger. Repeating from the same inputs produces the same numeric output.
- Frontend: Marketplace shows one executable listing, rule/version, capital, coverage, costs/funding provenance and its computed equity series from the API. Error, empty and unavailable states are tested. Existing R2 routes remain accessible.

## Phase 2 — Marketplace operations checkpoint

The approved Phase 2 brief extends Slice 1 with four versioned executable listings, persistent subscriptions, a shared observed-history paper session, operational strategy views and portfolio accounting. This implements the Marketplace portion of the operating model ahead of live public data. The structured Custom Trading Bot scope below is the recommended next milestone. Future correlation needs compatible return series from both origins and remains planned. See [Phase 2 methodology and evidence](historical-paper.md).

## Phase 3 checkpoint

The structured Trading Bot, shared custom execution, and descriptive Guardian correlation for observed historical backtests and paper sessions implement the approved Phase 3 scope of Slices 2 and 3. The paper matrix and perpetual overlap implement the supported portion of Slice 5. See the [measured demonstration](strategy-intelligence.md#actual-observed-acceptance).

## Slice 2 — Custom builder and executable backtest

**Dependencies:** Slice 1 market catalog, runner, fill/ledger and versioned history.

**Deliverable:** Structured configuration, lifecycle and end-to-end backtesting for EMA crossover, RSI mean reversion, momentum and Bollinger Band mean reversion. Persist each configuration version and backtest run. A dedicated breakout template and optional stop/target execution remain future extensions.

**Acceptance:** Unit tests cover invalid parameters, unsupported expressions, indicator warm-up, independent indicator and signal fixtures, and legal transitions. Integration tests run a Custom and Marketplace variant with identical rule/data/cost metadata and reproduce the same behavior. Frontend validation checks draft creation, reported validation errors, version publication and displayed backtest results.

## Slice 3 — Pairwise historical Guardian comparison

**Dependencies:** Slices 1 and 2, with compatible strategy equity/return series and enough observations. Register sample, window and timing rules before inspecting pair outcomes.

**Deliverable:** One pairwise API and screen for any two eligible strategies with historical Pearson, Spearman, rolling correlation, aligned equity and returns, overlap count/window/frequency, shared instruments and available direction/volatility/stress data. Both product areas link directly to pair comparison.

**Acceptance:** Unit tests cover equal ranks/ties, perfect positive/negative correlation, aligned UTC gaps, frequency incompatibility, unequal warm-ups, constant series, sample minimum and rolling counts. Integration computes a known pair result from ledger outputs and pins each run's provenance. Frontend validates the Marketplace→Guardian and Bot→Guardian paths, the pair selectors, and explicit unavailable states. Historical and live paper mode labels cannot be substituted for one another.

## Slice 4 — Shared live paper execution

**Phase 4 checkpoint:** Implemented the opt-in public BTCUSD/ETHUSD feed, finalized candle admission, reconnect and durable recovery, duplicate-fill protection, live account and strategy views, and session-scoped Guardian comparisons. Funding is a separate accounting milestone. [Live evidence and methodology](live-paper.md)

**Dependencies:** Slices 1–3, public WS verification and finalization/REST reconciliation contract.

**Deliverable:** Marketplace subscription/allocate/start/stop and custom Ready/Running/Paused/Stopped controls backed by actual evaluation and a persistent shared paper ledger. Add live paper comparisons from accumulated eligible observations using the Slice 3 interface.

**Acceptance:** Unit-test candle closure/clock rules, stale/duplicate delivery, size and safety checks. Integration puts both strategy origins on the same recorded feed, emits signals and orders, simulates fills, updates positions and equity, restarts without duplicate fills and recovers a dropped/out-of-order message. A separate bounded public-feed acceptance run proves paper execution can consume observed events; persistent restart details are verified with seeded fixtures. Frontend shows status, last evaluated candle, latest signal, simulated order status/positions/P&L and explicit live sample insufficiency. There is no private order submission.

## Slice 5 — Multiple strategies, portfolio matrix and external records

**Dependencies:** Slice 3 for comparisons and Slice 4 for an active account and current positions.

**5a. Portfolio and marketplace breadth.** Reach four to six executable marketplace listings, with historical performance, requirements disclosure and start/stop capability. Matrix cells support every origin combination and link to pair view. Show signed direction, shared instruments and supported volatility and scenario-tail overlap. Unit tests cover signed and zero exposures. Integration checks matrix symmetry, cell selection and unchanged statistics when only origin metadata differs. Frontend proves multi-strategy selection and navigates to the exact pair.

**5b. External imports.** Can be tested and shipped independently of 5a after Slice 3, with the Slice 4 ledger contract used when eligible trade records are normalized. Validate timestamped returns, equity and trade formats with attribution, coverage, supported fields and duplicate/rejection policy. Use an adapter-shaped boundary for future signed webhooks. Tests reject malformed timestamps and avoid inferring exposures or returns where data is missing. Compare one imported eligible series through the same API and show unsupported metrics explicitly in the UI.

## Slice 6 — Manual exposure and portfolio what-if

**Phase 5 checkpoint scope:** Unified manual BTC/ETH perpetual fills with the current paper strategy book. Portfolio ES and manual preflight use the same observed marks and simulated scenario context. Synthetic replay stays separate. Options and external position imports remain later extensions. [Shared paper portfolio](paper-portfolio.md)

**Dependencies:** Slice 4 paper ledger and 5a as-of exposures. Imported records are eligible only to the extent their input contract supports the requested measure.

**Deliverable:** Aggregate manual derivatives exposure with the current strategy book and compare adding a proposed strategy. Reuse deterministic position repricing, scenario coverage, budgets and counterfactual ES. Preserve MANUAL suggest-only and protected action workflow. Keep scenario-based diagnostics and accumulated performance separate.

**Acceptance:** Unit-test units and aggregation without double counting, side and cost convention, consistent base/candidate scenario rows, insufficient coverage, unrepresentable path dependence, small-baseline percent suppression, and neutral missing exposure. Integration demonstrates a preview from a pinned non-flat snapshot, explicit dollar and eligible percentage effects, immutable replay and append-only audit, no unauthorized reductions, and kill/stale enforcement where action exists. Frontend inspects manual and automated exposures and previews a third strategy with proper context and model labels.

## Slice 7 — Demo acceptance and delivery

**Dependencies:** Slices 1–6 and the complete required walkthrough in [Product requirements](PRODUCT_REQUIREMENTS.md).

**Deliverable:** Refine existing product areas without discarding R2 feature depth, document controls and data sources, verify the Compose startup path and add deterministic browser-level regression coverage. Preserve CI's existing checks and append deployment/runtime validation as supported.

**Acceptance:** Run the full marketplace→custom→historical pair→both live paper→positions/equity→Guardian→third-strategy script from a clean local account. A deterministic CI feed exercises the same contracts; a bounded Delta public feed run verifies connection, latency, readiness and provenance. Record the exact run window, output values and limits. Check unavailable/stale/offline states, keyboard/accessibility checks for changed screens, container restart/readiness, no real order path, and `make check`. Do not promise a positive correlation jump, a successful hedge or an early warning as a demo acceptance substitute.

## Decisions that precede measurement

- Slice 1 registers instrument units, signal interval, fill/mark availability, prices, paper cost/funding treatment and one published equity reconciliation case.
- Slice 3 registers return alignment, annualization if shown, sampling frequency, stress window and minimum counts, plus the treatment of inactive and undefined samples.
- Slice 4 registers WS closure, late data, gap/reconnect and restart policies before paper activation.
- Slice 6 registers scenario assumptions, candidate availability and treatment of model-only instruments before using those risk results. A change to frozen risk formulas or defaults needs independent scope and regression proof.
