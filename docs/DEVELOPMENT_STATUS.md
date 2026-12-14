# Guardian development status

**Current checkpoint:** Phase 5 on 2026-12-11. **Protected source baseline:** restored R2 at `5bf4e09f0f5ec914e860385082e5213363ec58bc` with the Phase 0–4 working tree preserved.

## Start here in future sessions

1. Read [AGENTS.md](../AGENTS.md), [Product requirements](PRODUCT_REQUIREMENTS.md), and the authorized milestone in the [implementation plan](IMPLEMENTATION_PLAN.md).
2. Use the [Phase 0 audit](CURRENT_SYSTEM_AUDIT.md) and [target architecture](TARGET_ARCHITECTURE.md) for baseline findings and implemented boundaries.
3. Use [Live Paper Trading](live-paper.md), the [Phase 3 report](strategy-intelligence.md), the [API contract](api.md) and [historical data methods](market-data.md) to reproduce the current implementation. Update this file at each checkpoint. [STATUS.md](STATUS.md) preserves the earlier legacy replay checkpoints.

## Phase 5 results

Trade records manual fills against the same paper account and marks as Marketplace and Custom strategies. Guardian reads both sources on the next request, and preflight pins its result to the committed account revision. A duplicate order reuses its original receipt. The synthetic replay desk, charts, budget, overlap, preview and audit remain accessible. The risk and simulation packages are frozen. [Unified ledger and risk methodology](paper-portfolio.md)

In an isolated demonstration using observed Delta candles through June 14, 2026 at 12:00 UTC, AlphaTrend BTC held 38 contracts. Adding a manual 25-contract simulated fill raised portfolio ES95 from **$179.33 to $297.32** on the same mark. The committed check matched preflight, the ledger showed two fills, and the $49,999.43 marked account reconciled within $0.000000001.

Final `UV_CACHE_DIR=/tmp/guardian-uv-cache make check` passed with **305 Python tests** in **115.26 s**, **81 frontend tests** in **5.34 s**, ruff, mypy, TypeScript, lint and the production/offline build. Both opt-in frozen cases, skipped in the ordinary run, passed separately via `GUARDIAN_FROZEN_ARTIFACT_DIR=/tmp .venv/bin/pytest -q tests/api/test_frozen_acceptance.py` (880 ticks). The starter TestClient deprecation warning and Vite main bundle-size warning remain. The hosted runtime's same-origin HTTP, application startup and WebSocket were checked by the integration suite.

The optional Render image serves the same browser and API from one process. A Free demo uses a fresh disposable paper account. [Hosted configuration](../README.md#disposable-render-demo)

The website uses an editorial light palette, on-device serif headings, and separate paper and replay navigation groups. Charts follow the new palette. Chrome verified the marked portfolio, a new manual simulated fill in Trade, Guardian’s updated ES95 on the same candle, and the independent replay line chart with daily markers. The frontend suite also validates the new contrast tokens and sub-cent fee display.

The [public Render demo](https://guardian-paper-demo.onrender.com/) went live on 12 December 2026 from `c62a6fa` on `codex/phase5-render-demo`. The Singapore Free service serves the redesigned dashboard and same-origin API. The public health check reported a warm simulated replay with suggest enforcement. Chrome rendered the replay price line, current positions and order preflight with its event stream connected. The hosted dataset catalog starts empty and the paper account is shared and disposable. The [beginner’s team guide](TEAM_GUIDE.md) explains the screens and demo flow.

## Archived Phase 4 checkpoint

## Phase 4 results

My Strategies can start an opt-in live paper session using observed BTCUSD and ETHUSD five-minute Delta India candles. Marketplace and Custom strategies share the existing ledger and execution model. The feed advances from matching public socket bucket boundaries and accepts only finalized REST candle pairs, recovers after gaps from the saved cursor, and commits the candle pair, account marks, strategy state and simulated fills atomically. Live decisions use a future opening price. Guardian keeps live paper returns in their own comparison mode. The risk and simulation packages and their tests were untouched.

The opt-in public smoke connected, recovered one paired candle and committed through **16:00 UTC (21:30 IST)** in **6.473 s**. It seeded only the session cursor and used observed Delta prices. The deterministic tests proved both strategy origins filled exactly once per intent under a concurrent recovery race, rejected replay control and historical comparison on a live session, and verified recovery from one-sided updates, a missing ETH candle and a forced socket disconnect. The initial full check found that the legacy isolation test prohibited even the new explicit public adapter import. Its network prohibition and secret checks now exercise the entire disabled startup and route flow.

## Phase 4 checks

- `UV_CACHE_DIR=/tmp/guardian-uv-cache make check` baseline passed **299 Python** and **77 frontend** tests. The final command passed Ruff, mypy, ESLint, TypeScript, production build and the offline bundle guard. It reported **303 Python tests passed** in **122.77 s** with **2 opt-in cases skipped**, and **78 frontend tests passed** in **4.13 s**. The TestClient deprecation and Vite bundle-size warnings remain.
- `GUARDIAN_FROZEN_ARTIFACT_DIR=/tmp .venv/bin/pytest -q tests/api/test_frozen_acceptance.py` passed both opt-in cases across **880 frozen ticks**. `git diff --check` passed.
- Chrome opened a fresh isolated live paper session, displayed **Connected to Delta**, and offered **Live Paper Session Comparison** separately in Guardian. The browser session was still waiting for its first full candle. The independent opt-in public smoke verified finalized candle recovery into the ledger.

Enable with `GUARDIAN_LIVE_PAPER_ENABLED=true make api`. The local prototype expects one live worker, has no funding, and reports fill booking time separately from the observed opening timestamp. [Setup, lifecycle, and measured evidence](live-paper.md)

---

## Archived Phase 3 checkpoint

## Phase 3 results

Trading Bot accepts structured, independently editable EMA, RSI, momentum and Bollinger rules for BTCUSD and ETHUSD at five minutes. Server validation checks the rules and usable data. Editable drafts and immutable published versions persist in the existing paper database. Each published version can run on observed history or join Marketplace instances on the existing shared paper account. Both sources use the same causal evaluation, execution and accounting. An independently configured EMA reproduced its matching Marketplace fills and equity on identical inputs.

Guardian compares Marketplace and Custom returns over common UTC intervals, in historical backtest or historical paper mode. It reports Pearson, Spearman, rolling measurements, paired sample counts and signed exposure overlap. Market asset correlation has its own view. The replay-based Synthetic Stress Lab remains available. The matrix is descriptive and can have different sample dates by pair. A 30-pair minimum, constant-series handling and full-period compounding keep unavailable values explicit.

The observed demo used 51,840 five-minute Delta India bars each for BTCUSD and ETHUSD. AlphaTrend BTC versus My BTC Momentum Bot had historical hourly Pearson **0.5856** and Spearman **0.3166** over **4,319** aligned hours. BTC/ETH asset return Pearson over those same hours was **0.8780**. In Historical Paper Replay, four mixed-source instances produced **34 simulated fills** across 864 paired bars. The BTC strategy pair had paper Pearson **0.6901** over **71** hourly observations, after correctly showing insufficient history at startup. Account equity reconciled to **$50,255.68** and survived restart with its published definitions, return marks and fill records. The [Phase 3 report](strategy-intelligence.md#actual-observed-acceptance) contains the full matrix, costs, run IDs, exposure and reproducible command.

## Phase 3 checks

- Before changes, `UV_CACHE_DIR=/tmp/guardian-uv-cache make check` passed 281 Python and 75 frontend tests. The Phase 2 observed replay reproduced its 18 simulated fills and $50,281.00 final balance through lifecycle and restart. The original AlphaTrend BTC backtest reproduced its exact run ID and ending equity.
- Final `UV_CACHE_DIR=/tmp/guardian-uv-cache make check` passed Ruff, mypy, ESLint, TypeScript, production build and the offline bundle guard. Pytest counted **299 passed, 2 opt-in skipped** in **111.43 s**. Vitest counted **77 passed** across 14 files in **3.87 s**. The existing TestClient deprecation warning and a Vite warning for the **502.15 kB** minified main bundle remain.
- `GUARDIAN_FROZEN_ARTIFACT_DIR=/tmp .venv/bin/pytest -q tests/api/test_frozen_acceptance.py` passed both opt-in canonical comparisons covering 880 ticks. Phase 3 adds a pure return-comparison module. Existing scenario risk formulas and the simulation package remain unchanged.
- `uv run python scripts/run_phase3_demo.py` is the reproducible observed market workflow. Ordinary CI uses local deterministic fixtures. Chrome reproduced the full four-strategy matrix and the mixed-source pair in both historical modes. It also displayed published Custom versions and the persisted paper balance. The final comparison walkthrough showed no console errors. The development preview logged one early close warning from the existing `/api/stream` WebSocket; the replay subsequently showed Connected.

## Phase 3 files

| Area | Added or updated |
| --- | --- |
| Rules, persistence and API | `apps/api/guardian_api/custom_rules.py`, `custom_store.py`, `trading_bot.py`, `paper_storage.py`, `strategy_registry.py`, `marketplace.py`, `historical_paper.py`, `main.py` |
| Quantitative comparison | `packages/risk/guardian_risk/return_comparison.py`, `apps/api/guardian_api/intelligence.py` |
| Frontend | `apps/web/src/screens/TradingBot.tsx`, `Intelligence.tsx`, `Marketplace.tsx`, `HistoricalPaper.tsx`, `Overview.tsx`, `components/ComparisonChart.tsx`, `api/tradingBot.ts`, `api/intelligence.ts`, `App.tsx`, `screens.ts`, `index.css` |
| Verification | `tests/backtest/test_custom_rule.py`, `tests/api/test_trading_intelligence.py`, `tests/risk/test_return_comparison.py`, `apps/web/src/TradingIntelligence.test.tsx`, `scripts/run_phase3_demo.py` |
| Documentation | [Phase 3 methods and evidence](strategy-intelligence.md), [API](api.md), [architecture](TARGET_ARCHITECTURE.md), [implementation plan](IMPLEMENTATION_PLAN.md), [market data](market-data.md), [assumptions](assumptions.md), and [README](../README.md) |

The additive `custom_drafts` table is created by the existing paper database initialization. Published definitions and accounting remain in the original paper tables. The current app uses one local historical account and BTCUSD/ETHUSD linear perpetuals with long/flat rules. Fees and slippage are modeled. Funding, live finalized candles, margin, liquidation and options remain outside the measured workflow. Existing [legacy ES95 and alert-timing issues](ENGINEERING_ISSUES.md) remain open. The checkpoint is local with no push or deployment.

**Recommended next milestone:** public-market paper execution. First verify five-minute candle finalization, reconnect gap recovery and duplicate suppression against the existing shared execution ledger. Reconcile funding as a separately tested accounting addition before reporting funding-inclusive performance.

---

## Archived Phase 2 checkpoint

## Phase 2 results

Algo Marketplace discovers four fictional executable listings with their latest computed backtests. Strategy details support historical backtests and a separate subscription form. My Strategies runs independent strategy instances on a shared historical BTC/ETH clock. Portfolio and Positions reports the actual paper balances and attributed exposure. Synthetic Stress Lab and the existing Guardian risk desk keep the frozen synthetic portfolio and its replay controls. Phase 2 also corrects the strategy detail units label to match BTC or ETH.

The observed acceptance replay used three instances with $10,000, $10,000 and $5,000 allocated from a new $50,000 paper account. Over 655 paired candles, they produced **18 simulated fills**. The BTC mark changed while paused, other instances continued to evaluate, BTC resumed and a separate simulated closing fill released its cash. The account reconciled to **$50,281.00** with zero residual. The persisted cursor, positions, orders, fills and timestamped returns survived a new application lifespan. Chrome displayed the four listings, the three strategy states on the shared clock and the same $50,281.00 account equity. [Methods, model limitations, run IDs and acceptance evidence](historical-paper.md)

## Phase 2 checks

- Ran `UV_CACHE_DIR=/tmp/guardian-uv-cache make check` before changes. The Phase 1 baseline passed **271 Python** and **72 frontend** tests. Reproduced the existing BTC result and independently checked the full Phase 1 equity series against its fills.
- Ran targeted registry, causal runner, market-grid, capital, lifecycle, restart and UI tests. Final `UV_CACHE_DIR=/tmp/guardian-uv-cache make check` passed Ruff, mypy, ESLint, TypeScript, production build and the offline resource guard. **281 Python tests passed, 2 opt-in skipped, 1 existing dependency warning** (117.87 s). **75 frontend tests passed** in 13 files (3.96 s). Vite printed a non-blocking warning for a 500.07 kB main chunk.
- Ran `GUARDIAN_FROZEN_ARTIFACT_DIR=/tmp .venv/bin/pytest -q tests/api/test_frozen_acceptance.py` separately. Both cases passed, covering 880 ticks. The risk and simulation directories and their tests match R2.

## Phase 2 files

| Area | Added or updated |
| --- | --- |
| Shared evaluation and definitions | `apps/api/guardian_api/backtest.py`, `strategy_registry.py`, `marketplace.py` |
| Paper account and session APIs | `apps/api/guardian_api/historical_paper.py`, `paper_storage.py`, `paper_routes.py`, `main.py`, `settings.py` |
| Discovery and operational frontend | `apps/web/src/App.tsx`, `screens.ts`, `index.css`, `screens/Marketplace.tsx`, `screens/HistoricalPaper.tsx`, `api/client.ts`, `api/marketplace.ts`, `api/paper.ts` |
| Verification | `tests/api/test_historical_paper.py`, `tests/backtest/test_strategy_registry.py`, `apps/web/src/HistoricalPaper.test.tsx`, `apps/web/src/Marketplace.test.tsx` |
| Documentation | [Historical paper methodology](historical-paper.md), [API](api.md), [architecture and diagrams](TARGET_ARCHITECTURE.md), [implementation plan](IMPLEMENTATION_PLAN.md), [assumptions](assumptions.md), [README](../README.md) and this status |

Phase 2 stays local with one current historical account/session. Historical paper execution excludes funding, live market events, exchange margin and liquidation. A retained position after the final observation stays marked at the final close and blocks replacing that session. The Phase 0 ES95 and alert-timing findings remain open in [engineering issues](ENGINEERING_ISSUES.md). No changes were pushed or deployed.

---

## Archived Phase 1 checkpoint

## Phase 1 product

Guardian still exposes the R2 replay risk desk, approval safeguards and manual simulated what-if ledger. **Marketplace → AlphaTrend BTC** now runs a versioned long-only EMA strategy against finalized observed Delta India market data. Backtests record attributed simulated orders, fills, positions, costs, equity and five-minute returns in a separate local SQLite file. The API provides dataset metadata and reusable return series. The browser shows the configured rules, period, computed equity and metrics, and actual simulated trade history. This phase adds no live execution, custom bot or correlation estimate.

## Evidence

- Fresh public import persisted **51,840 of 51,840** expected five-minute bars per instrument for BTCUSD and ETHUSD between June 14 and December 11 at 00:00 UTC (exclusive end). No missing intervals, duplicate rows or invalid observations were reported. The incremental repeat inserted zero rows and made zero candle-page requests. A separate current public sample aggregated 6/6 five-minute bars per instrument from one-minute data and confirmed the current bar can be returned before close.
- AlphaTrend BTC 1.0.0 with default settings on that BTC history went from **$10,000.00 to $7,988.86**, for **−20.11%** total return, **21.56%** maximum drawdown and **525** completed simulated trades. The run excludes funding. All **51,840** equity marks independently reconciled from the observed candles and simulated fills with a difference below `$2e-12`. [Measured run, dataset IDs and methodology](market-data.md)
- Chrome's local Marketplace walkthrough loaded the observed dataset, ran the backtest and displayed the computed chart, $7,988.86 ending equity, −20.11% return, and 525 completed trades, matching the API. FastAPI integration tests use deterministic response fixtures and require no exchange connection.
- Frozen replay equality passed separately across **880 ticks** in the two demo/long opt-in cases. `packages/risk`, `packages/sim` and their tests are identical to R2. The two legacy risk issues remain open and tracked in [Engineering issues](ENGINEERING_ISSUES.md).

## Checks

- `UV_CACHE_DIR=/tmp/guardian-uv-cache make check` passed. Ruff, mypy, ESLint and TypeScript passed. Pytest reported 271 passed, 2 opt-in skips, and the existing TestClient deprecation warning in 113.69 s. Vitest reported 72 passed in 12 files in 3.29 s. The production build and offline-resource verification passed, with a Vite warning for the 505.43 kB minified main chunk.
- Ran the two opt-in canonical replay comparisons separately. Both passed when explicitly given the local frozen artifacts. The local Delta connectivity, production build, UI walkthrough and independent financial reconciliation described above were run separately.

## Phase 1 files

| Area | Added | Updated |
| --- | --- | --- |
| Ingestion and storage | `packages/delta/guardian_delta/history.py`, `apps/api/guardian_api/market_data.py`, `scripts/ingest_history.py` | `apps/api/guardian_api/settings.py` |
| Backtest and API | `apps/api/guardian_api/backtest.py`, `apps/api/guardian_api/marketplace.py` | `apps/api/guardian_api/main.py` |
| Marketplace UI | `apps/web/src/screens/Marketplace.tsx`, `apps/web/src/components/EquityCurve.tsx`, `apps/web/src/api/marketplace.ts` | `apps/web/src/App.tsx`, `apps/web/src/screens.ts`, `apps/web/src/api/client.ts`, `apps/web/src/index.css` |
| Tests | `tests/delta/test_history.py`, `tests/backtest/test_engine.py`, `tests/api/test_marketplace.py`, `apps/web/src/Marketplace.test.tsx` | Existing frozen replay and desk tests retained |
| Documentation | `docs/market-data.md`, `docs/ENGINEERING_ISSUES.md` | `README.md`, `docs/api.md`, `docs/assumptions.md`, `docs/TARGET_ARCHITECTURE.md`, `docs/IMPLEMENTATION_PLAN.md`, this file |

## Open limits and next slice

Backtest execution supports BTCUSD linear perps, long and flat, on a contiguous local historical dataset. Fees and slippage are modeled. Funding, quotes, exchange margin/liquidation, live bar finalization/reconnect and official marketplace listings are outside this measured run. The stored history is local. Run the documented importer to reproduce it elsewhere.

The approved Phase 2 brief prioritized marketplace operations and historical paper execution before the Custom Trading Bot builder.

## AlgoHub redesign · P1 local checkpoint

The local frontend now opens on Risk Desk with four primary areas. Marketplace contains strategy subscriptions and session management. Trading Bot retains the rule editor. Activity provides audit and enforcement controls. The top bar reads the paper portfolio’s own observed BTC and ETH marks, labels the session source and provides a Paper disclosure and a persistent kill-switch shortcut. The paper feed supplies no options IV. All accounting and risk amounts remain in USD.

This checkpoint changes presentation and navigation only. The four-area shell supersedes the earlier sixteen-screen walkthrough. Existing HTTP contracts and risk formulas are preserved. Marketplace performance and fit are P2, shared exposure and scenario science are P3, the Aman risk and bot workflows are P4, and intervention automation, data fallback and deployment are P5.

## AlgoHub redesign · P2 Marketplace checkpoint

The four-area shell has a dark ticker and a warm, light workspace with sans-serif type. Marketplace shows the latest measured return, maximum drawdown, sampled equity and quoted backtest dates. The strategy detail checks a proposed allocation before handing off to the existing paper subscription flow. The paper account is the source of all fit estimates. No risk engine formulas or strategy defaults changed.

`uv run python scripts/seed_marketplace.py --database data/market.db` computed four default backtests over 12 September to 11 December 2026 UTC, using 25,920 finalized Delta India five-minute candles per run. Local results were AlphaTrend BTC −12.11% return / 13.63% maximum drawdown, AlphaTrend ETH −11.54% / 15.06%, BTC Momentum −5.06% / 6.51%, and BTC Mean Reversion −18.55% / 18.79%. The simulator included fees and slippage. In the recorded paper account, the AlphaTrend ETH preview moved expected tail loss from $302.04 to $429.51 with $10,000 in paper capital. The check reserved no funds.

The local directory covers four implemented strategies. Public hosting and bootstrapping the deployed dataset are scheduled for the deployment phase. Shared exposure science and the options-versus-trend demo are scheduled for later phases.

`make check` passed with 307 Python tests and 42 frontend tests. Two opt-in Python cases were skipped. Chrome verified the directory sparklines, saved backtest, fit reconciliation and successful simulated subscription on a copy of the paper account.

## AlgoHub redesign · P3 exposure and stress checkpoint

Risk Desk now shows position-based BTC/ETH factor exposures and named overlap. The manual and Marketplace previews show before-and-after P&L across identical spot and volatility shocks, together with expected tail loss from the same paper snapshot. The cross-screen API test checks the shared baseline and projected contributions after a real simulated fill.

The observed BTCUSD dataset produced 14 eligible shock days. BTC trend following had better P&L than the modeled options seller on 9 days. The worst days were −$773.55 for trend and −$322.67 for the options seller. These results do not support a reliable lower-tail ranking for trend. The screen displays both results and the missing options mark/IV limitation. Full options support and the seeded Aman journey remain later work.

A stale frontend/backend pairing can return a Marketplace fit 404. The P3 preview binds the matching API at port 8033 and serves its UI at port 5200. The recorded paper copy and ingested historical database provide the values in the checkpoint screenshots.
