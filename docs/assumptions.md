# Assumptions and decisions

## Phase 5 unified paper portfolio

- Manual buys reserve full entry notional, and user-directed sells can reduce or close that position. Reserve, cash, cost and realized P&L use the same account as strategy allocations. Quoted execution uses the last finalized close and existing fee and slippage defaults. A live quote older than two intervals or in a disconnected feed is unavailable.
- The observed paper book supplies marks and contract multipliers. The frozen package supplies the seed-42 synthetic scenario history and mixed two-day scenario set, with unneeded option inputs set to zero for perpetuals. The paper-specific risk limit is 5% of initial capital, independent of current ES. [Accounting and preflight](paper-portfolio.md)

## Phase 4 live paper market clock

- Live mode is explicitly enabled and uses physical UTC receipt time. A pair is eligible once both public WebSocket buckets advance and the five-second publication grace elapses. REST supplies the admitted traded candle to allow recovery without trusting a mutable socket payload.
- Recovery advances up to 120 contiguous pairs per cycle. The newest close may generate a new signal for 60 seconds. Older recovered candles update marks and indicators without generating historical orders.
- A live simulated fill uses an observed open strictly after the recorded decision or close request. Booking waits for finalized candle data and retains the actual booking time. The historical next-open convention remains separate. [Live paper methodology](live-paper.md)

This file records choices made while building Guardian. Per `AGENTS.md`, when a
requirement is ambiguous we take the simplest option, record it here, and keep
moving.

## Repository and environment

- **Repo root is this directory** (`/Users/aarushkumar/Downloads/carni4`). The
  layout in the brief (`packages/`, `apps/`, `scripts/`, `tests/`, `infra/`,
  `docs/`) sits directly here; there is no extra nested `guardian/` folder.
- Python **3.12** is pinned through `.python-version` and `requires-python`.
  Local development uses uv 0.13.13. The web app uses Node 20 with npm.
- The workspace is a uv workspace with four members: `guardian-risk`,
  `guardian-sim`, `guardian-delta`, `guardian-api`. All internal dependencies
  resolve through `[tool.uv.sources]` in the root `pyproject.toml`.
- SQLite is the only datastore. The default path is `data/guardian.db`; the
  directory is created on API startup. Compose mounts a named volume at `/data`.
- Secrets are read only from environment variables. `.env.example` contains
  blank placeholders; `.env` and `*.db` are git-ignored.

## Deployment scope

- **Local Docker only for now.** The "deployed URL works" item in the definition
  of done is deferred to Phase 7. At Phase 0 the supported demo is
  `make demo`, serving the web app at `http://localhost:8080` and the API at
  `http://localhost:8000`.
- `make demo` must not depend on external services at runtime. The Delta probe
  is a separate, explicit, read-only script and is not part of the demo path.
- Live trading is out of scope. `GUARDIAN_MODE=live` exists in configuration but
  Guardian never places real-money orders.

## API and contracts

- **Health route name:** `/healthz` is the primary liveness route. `/health` is
  an alias with the same response. Both return `status`, `service`, `mode`,
  `enforcement` and `simulated`.
- Settings default to the safe combination `GUARDIAN_MODE=replay` and
  `ENFORCEMENT=suggest`. Empty secret values are normalised to `None`.
- All ten shared contracts (`Instrument`, `Fill`, `Position`, `MarketState`,
  `RiskReport`, `CollisionReport`, `Fingerprint`, `PreviewResult`,
  `Intervention`, `AuditEvent`) carry `simulated: bool`. It defaults to `True`
  so an unlabelled value fails safe; a producer must opt in to `False` only for
  a real feed or order.
- In this phase every response is simulated. The web app shows a persistent
  SIMULATED badge and the footer disclaimer on every screen.

## Phase 0 UI shell

- All eight screens (Overview, Collision, Preview, Budget, Inbox, Audit,
  Compare, Settings) are navigable and show explicit empty states.
- The replay control bar is hosted globally from Phase 0, as required, but its
  controls are local chrome only. The deterministic replay engine arrives in
  Phase 2; no replay figures are displayed yet.
- The Settings kill switch is rendered but disabled until interventions and the
  gate exist in Phase 5. It is not presented as active.
- No demo numbers are hardcoded. Empty states describe what will be computed.

## Delta Exchange India testnet probe

`scripts/check_delta.py` checks the public endpoints at
`https://cdn-ind.testnet.deltaex.org` without credentials and records:

1. option-ticker coverage of mark price, implied volatility and greeks;
2. BTC and ETH option chains and expiries from `/v2/products`;
3. top-of-book liquidity and `/v2/l2orderbook/{symbol}` depth;
4. rate-limit headers and any HTTP 429s seen in a small public burst.

If the network or an endpoint is unavailable, that section is written as
`unverified` with the reason; the script still exits successfully unless
`--require-verified` is passed.

**Observed snapshot at Phase 0 (2026-12-08).** Re-run the script for current
values; these are observations, not constants:

- `/v2/products` returned 797 products, of which 777 were options: 383 BTC and
  302 ETH contracts. Both underlyings had 8 expiries in the product feed.
- Every option ticker sampled for BTC (383/383) and ETH (302/302) exposed
  `mark_price`, `mark_vol` (mark IV) and the `greeks` object with delta, gamma,
  vega and theta.
- `/v2/l2orderbook/{symbol}` returned HTTP 503 at probe time, so depth is
  reported from ticker top-of-book quotes and the L2 section is marked
  unverified/partial.
- No `x-ratelimit-*` headers and no HTTP 429 were observed on the public
  endpoints during the probe. This is not a guarantee of a public rate limit.

Run it with:

```bash
uv run python scripts/check_delta.py
uv run python scripts/check_delta.py --out /tmp/guardian-delta-check.json
```

## Testing and CI

- `make check` runs ruff lint, ruff format check, strict mypy on the Python
  packages/API, pytest, and the web lint/typecheck/build. It is the gate used
  before every commit.
- CI mirrors `make check` and additionally builds both Docker images and runs
  gitleaks. The deployment job is intentionally absent until Phase 7.
- Golden replay tolerances and the exact confidence-interval method are left to
  Phase 1 and will be recorded here when the risk maths lands.

## Phase P1 addendum (2026-12-10)

- **Regime-based correlation is Core.** Collision reports calm and stress
  correlation separately, driven by the regime detector. Start with a rule-based
  regime (realised-vol and IV-change thresholds, with hysteresis) behind the same
  interface, then upgrade to a 3-state GaussianMixture only if time allows.
- **MANUAL strategy.** Any fill or position without a strategy attribution is
  assigned to the reserved `strategy_id = "MANUAL"`. In live or testnet mode,
  MANUAL is the account position per product minus the sum of attributed
  strategy positions. MANUAL is included in the ledger, scenario P&L, ES95,
  marginal ES and collision, and is never auto-reduced by the controller
  (suggest-only).
- **Guardian Gate is Core** and stays in P3 rather than being treated as an
  overdeliver.
- **Delta greeks and IV are a cross-check only.** A test compares Delta's
  published greeks and IV against our Black-Scholes output. Delta values are
  never the source of truth, and `packages/risk` stays pure.
- **TDD order:** write failing tests first for `bs`, `tail`, `ladder` and the
  MANUAL attribution rule, then implement to green.
- `make replay` and `make seed` print `not built until Phase 2` and exit 0 until
  the Phase 2 scripts exist.

## Dependency reasons

Recorded after the Phase 0 audit flagged that commit messages did not carry the
required one-line reasons.

- **numpy** — vectorised Black-Scholes, greeks, scenario matrices and P&L.
- **scipy** — distributions, optimisation and bootstrap helpers for tail risk.
- **pandas** — replay history and scenario/P&L data frames.
- **scikit-learn** — GaussianMixture regime model and fingerprint clustering.
- **pydantic** — v2 data contracts shared across packages and the API.
- **httpx** — Delta REST adapter, API tests and the read-only testnet probe.
- **websockets** — Delta market-data stream.
- **fastapi** — HTTP API and OpenAPI schema.
- **pydantic-settings** — environment-backed settings and secret handling.
- **sqlalchemy** — SQLite persistence.
- **uvicorn** — ASGI server for `make dev` and Docker.
- **pytest** — unit and API test runner.
- **pytest-asyncio** — async API route tests.
- **hypothesis** — property tests for risk invariants.
- **ruff** — lint and formatting gate.
- **mypy** — static type checking, strict for `guardian_risk`.
- **React / React DOM** — dashboard UI.
- **Vite / @vitejs/plugin-react** — dev server and production build.
- **TypeScript / typescript-eslint** — strict typing and web lint.
- **Tailwind CSS / @tailwindcss/vite** — dark trading UI styling.
- **TanStack Query** — API cache, loading and error states.
- **Recharts** — ES gauge, collision heatmap and budget charts.
- **eslint + React hooks/refresh plugins** — web lint gate.

## P1 implementation assumptions

- **Black-Scholes units:** `tau` is in years. `bs_greeks` returns vega per
  1.0 change in volatility and theta per year; the ledger converts these to
  dollar vega per vol point and dollar theta per day.
- **Expiry and bad inputs:** at `tau = 0` prices are intrinsic and
  gamma/vega/theta are zero. Negative spot, strike, tau or sigma, unknown option
  kinds and NaN inputs raise `ValueError`.
- **Ledger units:** dollar delta = delta * spot * multiplier * size; dollar
  gamma is per 1% spot move; dollar vega is per volatility point; theta is per
  day. Exposure vectors are divided by strategy allocation, and a non-positive
  allocation yields a zero vector rather than a division error.
- **MANUAL derivation:** replay mode has no account feed, so MANUAL is empty
  unless positions are explicitly labelled. In testnet/live, MANUAL =
  account net per symbol minus the sum of attributed strategy nets, excluding
  any existing MANUAL positions from the attributed total.
- **Regime thresholds:** the rule-based detector enters stress at realised vol
  0.70 or |IV change| 0.030, holds stress until both fall below 0.60 / 0.020,
  enters calm at 0.35 / 0.015, and holds calm until 0.45 / 0.025. The GMM, if
  built, must implement the same `RegimeDetector` protocol; `iv_level` is
  carried now for that upgrade.
- **Scenario construction:** every source is seeded explicitly. Bootstrap and
  stress-weighted draws scale daily shocks by `sqrt(horizon_days)`. The
  deterministic grid is a base case plus spot -5/-10/-20% crossed with
  IV +10/+20 vol points with BTC and ETH pinned to correlation one. The
  stress-weighted source targets 70% stress rows by default and falls back to
  all history when none was classified stress.
- **Tail risk:** loss = -(scenario P&L). With k = max(1, ceil((1 - confidence) n)),
  VaR is the k-th largest loss, ES the mean of the k largest, both floored at
  zero so a profitable tail is not a risk charge. Marginal ES is the mean loss
  of each strategy over the same tail set and sums to the unfloored ES.
- **Collision:** calm and stress Pearson correlations use only scenarios in
  that regime, and return 0 when there are fewer than three observations.
  `score = 0.5 rho_stress+ + 0.3 rho_calm+ + 0.2 cos+` when exposure vectors
  exist, otherwise `0.7 rho_stress+ + 0.3 rho_calm+`, clipped to [0, 1].
  `jump = rho_stress - rho_calm` is reported alongside the two correlations and
  quoted in the reason. `coexceed` is the share of scenarios where both
  strategies are in their own 95% loss tail. Pairs are unordered and sorted
  riskiest first.
- **Budgets:** the ES budget is split by allocated capital, with a missing
  allocation treated as unit weight. Usage is each strategy's positive
  marginal ES rescaled so positive usages sum to ES95; hedges use zero budget.
- **Confidence:** LOW when fewer than 20 observations feed the ES tail (`k`),
  even if the bootstrap interval is narrow. Otherwise HIGH when the interval
  width is at most 50% of the ES95 point estimate. A zero point estimate uses a
  1.0 absolute width tolerance so an empty book reads as high confidence.
- **Ladder:** utilisation bands are GREEN below 80%, AMBER from 80% to 100% and
  RED at or above 100%. Exit is asymmetric: RED holds until below 90%, AMBER
  holds until below 70%, and levels step one at a time. Targets are strategies
  at or above 100% of their own budget, ordered by excess usage; if that
  selection is infeasible the ladder escalates to all positive contributors.
  MANUAL and hedges are never scaled, and the decision is a suggestion only.
  `uniform=True` restores the earlier all-contributors rule. The scale solver
  bisects the largest common scale in [0, 1] that keeps ES95 within budget and
  verifies it.
- **Fixtures:** the trend follower is a convex long-gamma *proxy instrument*
  (`InstrumentKind.PROXY`), not an option straddle. Its P&L per unit is
  `spot_beta * r + abs_spot_beta * |r| + iv_beta * dIV` with `r` the relative
  spot move and `dIV` the additive IV change. The demo proxy uses
  `spot_beta=0`, `abs_spot_beta=4`, `iv_beta=0.5`, size 12,000. The abs-spot
  term gives two-sided convexity; the IV term makes it a stress hedge. This is
  a documented proxy for trend-following convexity, not a tradeable instrument,
  and its exposure vector treats abs-spot as dollar gamma per 1% move. The demo
  book also carries two MANUAL legs: a short ETH perp hedge and a long BTC perp
  that adds to the downside tail.
- **Correlation artifact:** the earlier trend proxy was a long ATM BTC straddle.
  With only BTC spot and BTC IV as drivers it was an almost exact mirror of the
  short BTC strangle, so the pair correlation printed as -1.00. The proxy now
  has its own spot, abs-spot and IV coefficients, and the short-vol vs trend
  stress correlation is strongly negative (about -0.72 at K=3000, seed 11) but
  not -1. A test asserts no pair in the demo book reaches |rho| = 1, and a
  separate test asserts two byte-identical strategies do reach 1.
- **Preview:** ES before/after reuses the snapshot's base scenario set and base
  P&L matrix through `RiskContext`; only the candidate is repriced, and its
  columns are added to the base matrix (adding to an existing column when the
  candidate reuses a strategy id). Therefore `preview.es_before` is *exactly*
  `snapshot.report.es95` for the same book, seed and scenario set. The earlier
  checkpoint differed only because preview was given the fixture bootstrap set
  while snapshot built its own synthetic history from the same seed; those are
  different histories, not a numerical inconsistency. `marginal` is the ES
  difference and `delta_pct` divides by ES before. Collisions are filtered to
  pairs involving the candidate. `shock_replay` stays empty until dated replay
  history exists in Phase 2, because `ShockReplay.day` needs real dates and
  scenarios carry none today.
- **Candidate ranking:** `risk.rank_candidates(book, candidates, market, seed)`
  builds one base context, previews every candidate against it, and sorts by
  `marginal` ascending (most risk-reducing first, ties by candidate id). Each
  result carries the normal preview fields plus a 1-based `rank`. The fixture
  ranks candidate D (another trend follower) first and C (another BTC options
  seller) second at K=3000, seed 11.
- **Snapshot:** `risk.snapshot(book, market, seed)` uses K=3000 bootstrap
  scenarios over a 2-day horizon by default, a 1000-resample bootstrap CI
  seeded with `seed + 7`, and a demo budget of 90% of the computed ES95 unless
  `total_budget` is supplied. When no history is supplied it builds a seeded
  600-row synthetic history (correlated BTC/ETH moves, IV up on sells), labels
  everything `simulated=True`, and documents that callers should pass real or
  replay history. `shares` are positive marginal contributions normalised to
  sum to one. The snapshot never executes anything.
- **Performance:** `build_pnl_matrix` is vectorised across scenarios (one
  Black-Scholes call per position instead of one per scenario), and
  `bootstrap_ci` resamples in chunks with `np.partition` instead of a Python
  loop. At K=3000, seed 11, snapshot dropped from about 2.5 s to about 51 ms and
  a cached preview with a candidate from about 4.8 s to about 9.5 ms. At
  K=10,000 the same paths take about 160 ms and 28 ms. `RiskCache` is an
  explicit object keyed by book hash + market hash + seed + scenario digest, not
  module-global state; a caller that wants reuse passes the same cache or the
  `RiskContext` from a snapshot. Interactive paths may use K=1000; checkpoints
  use K=3000 and the K=10,000 run is the headroom check.
- **Proxy exposure units:** the proxy P&L is quoted in relative returns
  (`spot_beta * r`), so its dollar delta is
  `spot_beta * multiplier * size` with no extra spot factor, and its dollar
  gamma per 1% relative move is `abs_spot_beta * multiplier * size * 0.01`.
  Tests assert that the exposure vector matches the P&L the proxy actually
  produces for small spot and IV shocks.
- **Preview base validation:** when a caller passes `base`, the book, market and
  scenario set must match the context, otherwise `preview_candidate` raises
  instead of silently mixing markets or ignoring a different scenario set. This
  keeps `es_before` an exact snapshot number, not a number from a stale context.
- **Empirical collision (optional):** `empirical_collision(DatedPnL(...))` takes
  dated P&L observations per strategy plus one regime label per day and returns
  the same `CollisionReport` shape with calm and stress correlation, jump and
  joint-tail fraction per pair. It reuses the scenario scoring formula without
  exposures (`0.7 stress_rho+ + 0.3 calm_rho+`); a regime with fewer than three
  observations reports zero correlation. It is not wired to the API yet; Phase 2
  will feed it replayed daily P&L.
- **Non-finite inputs:** `var_es` and `bootstrap_ci` reject NaN and infinite
  losses with `ValueError` rather than propagating them into JSON.
- **Ladder and MANUAL:** a MANUAL budget breach produces a separate
  `manual_breach` flag and `manual_reason` text on the ladder decision. It is
  never added to `targets`, never scaled, and never auto-executed. Strategy
  targets are still chosen only from non-MANUAL positive contributors. When
  MANUAL has zero allocated budget the reason says "no allocated budget" rather
  than printing "inf%".
- **Fingerprint:** rules-only for now; no clustering or model inference.
  Archetype scores count deterministic evidence from the strategy's exposure
  vector (short/long vega and gamma, dominant net delta, positive theta with
  small gamma/vega, gross leverage) and are softmax-normalised into a
  distribution. `top_factors` quotes the rules that fired and `confidence` is
  `0.5 + 0.5 * (p_top - p_second)`. A strategy with no evidence at all (for
  example a zero-size leg) gets a uniform distribution, zero confidence and the
  factor "flat exposure: no archetype evidence" instead of being labelled
  directional. Clustering remains the Phase 2 upgrade; the rule path is the
  documented fallback.

## Hostile review (Phase 1 wrap-up)

Every item below was exercised with real code. High and medium findings were
fixed tests-first; no low finding was deferred.

| # | Probe | Severity | Status |
|---|---|---|---|
| 1 | preview ES before vs snapshot | high if broken | passed: exact match with and without `base`, including a reused strategy id |
| 2 | stale or colliding `RiskCache` entry | high if broken | passed; key now also hashes spot, IV, rate and timestamp |
| 3 | proxy exposure vs its P&L | medium | fixed: dollar delta no longer carries a spurious spot factor; delta/vega agree with repriced P&L |
| 4 | pair with \|rho\| = 1 | medium if broken | passed across seeds 1-7 and K in {30, 60, 200, 800}; identical strategies still reach 1 |
| 5 | `rank_candidates` ties, empty and bad ids | medium if broken | passed: stable id tie-break, neutral empty candidate, invalid id raises |
| 6 | MANUAL ladder edges | low | fixed: zero allocation reads "no allocated budget"; no MANUAL leg and MANUAL-only book do not crash |
| 7 | fingerprint distribution | low | fixed: flat strategy is uniform with zero confidence, not directional |
| 8 | K=10,000 performance | low | passed: 160 ms snapshot, 28 ms cached preview |
| 9 | cross-process determinism | high if broken | passed: identical SHA-256 of the report in two fresh processes |
| 10 | loss convention edges | low | fixed: non-finite inputs raise; k=1, profitable tails and confidence bounds behave as documented |

A stale `base` from a different market or scenario set was an additional
medium finding during the review: it silently returned the old book's ES. It is
now rejected with `ValueError`, with tests.


## P2 parameters (fixed before strategy correlation measurement)

- Calendar: daily crypto observations use 365 days/year, including weekends; the
  calm-to-spike cue is day 21 to preserve three elapsed weeks.
- Initial BTC/ETH spot 100,000/4,000 USD: illustrative simulated price levels.
- Base annual BTC/ETH volatility 38%/52%: representative moderate crypto volatility.
- Annual drift 5%/3%: small drift relative to volatility.
- Return-shock correlation blends 0.55 to 0.90 with the vol state: moderate calm
  coupling and stronger stress coupling; strategy correlations remain measured.
- Daily log-variance innovation 0.12, increased by stress, and mean reversion
  0.035: persistent stochastic volatility. Existing preset shock sizes and
  jump probabilities are retained without fitting strategy outcomes.
- Spike multiplies vol by three and adds -7%/-9% log returns: a simulated
  severe crypto selloff. Compare presets are hypothetical analogues, not history.
- IV = 1.08 times own volatility plus downside-return and own-price drawdown
  skew: a modest volatility premium and downside demand.
- Strategy sizes: A 0.5 BTC per leg, B 12 ETH per leg, C 0.4 BTC per leg,
  D 50,000 USD trend notional, MANUAL 0.1 BTC long: small retail algo portfolios.
- A rolls daily with 7-day expiry at +/-5%; B opens Friday through Monday
  with 5-day expiry at +/-7%; C rolls every 3 days with 10-day expiry at +/-3%.
  Different tenors and strikes represent independent premium-selling rules.
- D uses the sign of the trailing 3-day BTC return, lagged to the next tick:
  a minimal causal perp trend rule, with no proxy instrument.
- Fees 5 bps of notional and slippage 2 bps of quoted price per fill:
  illustrative simulated execution costs, not verified exchange tariffs.
- Budget is fixed at twice the first tick ES, determined before replay;
  hysteresis is delegated unchanged to packages/risk. No desired transitions
  or correlations are imposed.

## P2 replay accounting and checkpoint (2026-12-10)

- The 60-day warm-up uses the selected preset without its scheduled spike,
  seed + 1000, and calendar dates immediately before replay. Its shocks and
  completed replay days alone feed snapshot; intraday ticks do not see the
  current day's completed shock. This is explicitly simulated prior history.
- Four equally spaced ticks span each UTC calendar day; a close is midnight
  at the next day's boundary, labelled by the day whose P&L it closes.
  Arbitrary fractions are represented to datetime microsecond precision.
- Strategy fills execute at the first tick. Cash changes by signed fill value
  plus fees; equity adds current Black-Scholes option values or perp spot.
  Daily differences include realised/unrealised P&L, fees and slippage; B's
  flat weekdays remain observations rather than being dropped.
- The base book is A + B + unattributed MANUAL long BTC. C and D are independently
  simulated candidate streams, excluded from base risk until preview.
- Preview uses the spike-day close, with the exact snapshot context. Shock
  replay is retrospective: three worst base-book net P&L days and each
  candidate's same-day net P&L added. It is not a historical-market claim.
- Replay controls accept explicit elapsed tick units, never a wall clock. Seek
  builds missing ticks causally and reuses captured ticks when going backward.
  Per-tick elapsed_ms is observational profiling and excluded from the golden.
- Golden seed 42, K=3000 stores all ES and ladder values, empirical correlations
  and spike previews with rtol=1e-7, atol=1e-6. It freezes actual results, not
  desired acceptance targets. No parameters changed after A/B was measured.
- Observed acceptance gaps: A/B jump +0.232830 (<0.3); spike-close C marginal
  ES 0 versus D +2079.797566; ladder has reversals across real threshold
  crossings. No smoothing or tuning was added to hide these results.
- Spike-close base ES is zero; packages/risk returns delta_pct=0 for a zero
  denominator. The demo must describe dollar changes and disclose that a
  percentage comparison is undefined there. Risk code was not changed.
- Suggested claim: independent sellers can share substantial risk; measured
  stress correlation depends on trading schedules and the replay path.
- P2 is implemented but acceptance is not fully met. Do not label it complete
  or advance to P3 without the user's checkpoint decision. Full measurements
  and remaining issues are in docs/STATUS.md.

## P1.1 additive measurement review (2026-12-10)

This section supersedes the P2 bootstrap-only measurement checkpoint above.

- P1 maths and defaults are unchanged. The exact checkpoint uses
  `demo_scenarios(k=3000, seed=11)` from the test fixture, not snapshot's default
  synthetic history: ES95 12538.743697680819, D delta -0.15312055358486534,
  C delta +0.465252061363011. An exact regression protects these values/ranks.
- Replay now calls the existing `build_scenarios`: K bootstrap draws + K
  stress-weighted draws + the existing 7-row deterministic grid. K=3000 means
  6007 total scenarios, not 3000. No shock size, horizon, stress fraction,
  market/strategy parameter or ES formula was changed. The budget formula is
  still twice initial ES; its value changes with corrected scenario coverage.
- Coverage validity is additive: stress share >=5% OR the entire labelled
  deterministic grid is present with matching shocks. Counts and grid evidence
  are deterministic. Invalid coverage flags reports and ladder explanations
  with "insufficient stress coverage"; it never overwrites ES or forces a level.
- ES remains floored at zero. A live book may legitimately have empirical ES
  zero. Continuous exposure and adequate scenario coverage are tested separately.
- D's initial signal uses the already generated causal warm-up returns, so it
  has exposure on the first tick; its lagged three-day sign rule and notional
  are unchanged. Option rolls were already atomic between captured ticks.
- Correlations use 6-hour MTM changes on the positions held at interval start:
  sum(size * multiplier * (new mark - old mark)). Fees, slippage and realised
  cash transfers do not enter this statistic. Net daily accounting remains
  available for shock_replay. First inception tick is excluded.
- Pair masks require both strategies to be non-flat at both interval endpoints.
  B statistics therefore use only active overlap intervals; Monday exit and
  Friday entry intervals are excluded, not zero-filled.
- Bootstrap design was fixed before reading revised A/B results: 1000 seeded
  moving-block replicates, block length four observations (24 hours), with
  blocks drawn on the original clock before overlap/regime filtering. The same
  paired draws produce calm/stress rho intervals and their jump interval;
  percentile 2.5/97.5 endpoints are used. Missing/constant replicates are omitted.
- Low confidence is conservative: ANY of calm, normal or stress has n<30, or
  either correlation interval is unavailable. Diagnostic tables include these
  pairs with labels; `collision_headlines` excludes them. No rule was revisited
  after observing A/B. Six-hour interpolation is smooth, so n is not an effective
  independent sample count and the block intervals remain exploratory.
- Optional ladder dwell defaults to zero, preserving P1. Replay passes four
  ticks and the prior level plus its age. Upgrades remain immediate; downgrades
  wait 24 hours since the last change and still use existing hysteresis bands.
- Peak exposure is defined before measurement as maximum gross underlying
  notional of A+B+MANUAL across the entire pre-spike prefix. Previews share that
  non-flat tick's risk context; dollar and percentage changes are both reported.
- long_run was fixed before its pair statistics were measured: 150 days, three
  50-day cycles, seeds seed/seed+1/seed+2, using unchanged calm_to_spike model
  parameters and each cycle's day-21 shock. Volatility state resets between
  cycles, prices are stitched continuously, and boundary IV changes are retained.
  These are designed simulated regime episodes, not historical evidence.
- Regime inspection found the generator uses the FIXED initial average vol as
  baseline, not a rolling baseline. Thresholds were left unchanged as requested.
  Demo labels remain stress on 48/49 days from the spike onward; do not claim
  rolling adaptation or post-spike recovery. long_run has explicit cycle resets.
- Prior bootstrap-only seed42 golden is retained as golden_seed42_bootstrap.json
  for before/after diagnosis; the current golden freezes the corrected mixed
  replay. p1.1 denotes additive risk compatibility, not P3 authorization.

## Final P2 review loop (2026-12-11)

- User authorized direct project-context exchange with Claude's existing
  "Hackathon proposal build plan" chat. Claude's review is checked against code;
  repository rules and the user's scope take precedence. No risk changes here.
- Review amended the non-economic ES continuity assertion into a diagnostic:
  ES down >75% while gross notional changes <5% records raw tail mean, IV/life
  changes, coverage and two snapshots of the current book under identical
  scenarios at previous/current markets. This comparison includes both time
  and price effects; it is not a pure decomposition. No ES floor is added.
- A negative mean tail loss does not imply every tail scenario is profitable.
- Registered labels use BTC EWMA squared daily log returns, alpha=.5 (one-day
  half-life), annualized by 365; baseline median of prior 30 EWMA vols excludes
  current day. Fourteen synthetic prior days (seed+2000) initialize labels.
  All state changes dwell two days; thresholds 2.0/1.3/.9 remain fixed. Existing
  generated prices/IV/shocks are byte-identical. This changes labels only.
- IV is an annualized fraction, not percentage: 1.97 is 197%. Existing model
  can generate extreme vol and clips IV at 3.0. It is a known simulation
  limitation, not a unit conversion bug. No saved numeric IV range from the
  Dec 8 Delta probe was found; historical range comparison is unverified.
- E definition was fixed before measurement and approved in review: long .4 BTC
  each leg, +/-3% OTM, 14-day maturity, weekly roll. Declared allocation equals
  C at $50,000. D remains path-dependent: the static scenario engine cannot
  represent trend-following convexity, so D is not presented as a hedge.
- Daily empirical measurements sum six-hour MTM, omit any day without all four
  active intervals for either strategy, and use seeded two-day block bootstrap.
  n denotes full active-overlap days, not tick counts or a fitted statistical
  effective sample size. Thirty-observation rule is applied unchanged to days.
- Structural correlations are hypothetical scenario correlations; observed n in
  days is N/A. Source history-day counts and two-day horizon are shown separately.
- Review replaced the old RED-before-peak fixture assertion with reported AMBER/
  RED lead time. Registered rolling labels produce a late RED in the demo.
  No threshold/budget tuning is performed. Optional equity-budget revision is
  not taken because account equity has not been independently specified.
- Final-pass canonical checkpoint is `uv run python -m guardian_sim.report`;
  the old scripts/run_replay.py metadata describes the prior measurement method
  and is not used for the final checkpoint (scripts are outside this fix scope).
- Atomic expiry guard uses the existing two-day horizon plus one six-hour tick
  (2.25 days); it does not alter A/B/C scheduled rolls on the measured paths.
- Final review reports first AMBER and RED as exact observed states, with signed
  hours before peak-loss CLOSE. A direct GREEN-to-RED jump can make first AMBER
  occur after first RED. Negative lead times are explicit failures of early warning.
- Fresh read-only Delta probe (Dec 11) failed hostname resolution in this sandbox;
  current testnet IV comparison remains unverified. No calibration was performed.
- Final Claude review agreed to freeze/tag P2 and preserve adverse findings.
  Reviewer prose reused an older A/C stress correlation (~.95). The actual final
  long_run daily result is .9956204804526394 calm / .9670470801764306 stress;
  computed checkpoint tables override reviewer prose. External model suggestions
  are reviewed, never treated as numerical evidence or unrestricted authorization.

## P3 API/controller/Gate decisions (2026-12-11)

P2 is frozen at `p2-complete` (`3239da22f19574ca3797b07f653a162bb10e5aae`).
P3 changes only apps/api, tests and docs; risk/sim formulas, defaults, market and
strategy parameters are unchanged. Claude's project chat provided and reviewed
the P3 contract; its original linear Gate ES formula was withdrawn because the
API may only orchestrate the existing risk evaluator.

- Frozen report artifacts omit positions, CI/budget/scale details and arbitrary
  tick previews. The adapter derives them using frozen Replay/risk functions,
  verifies ES95 and ladder exactly against a supplied artifact, and labels output
  api_derived. Both preset equality results are measured in p3-checkpoint.json.
- Read records are explicit JSON projections (no executable deserialization),
  persisted beside SQLite with a source/artifact digest and checksum. Startup
  computes/validates all records once, then loads them on warm restart. Risk
  contexts and statistics rebuild on demand after restart; their first request
  can be slow. Test-injected Catalog instances may bypass startup warming.
- One worker, one local demo user and no Delta import/network path. Management
  endpoints are local controls, not a deployed authenticated service. WAL plus
  BEGIN IMMEDIATE and process locks serialize proposals; read state is not a
  distributed multiworker service. Signature authentication applies to Gate.
- Fixed existing $50k candidate allocations only; unsupported allocation returns
  422. D is path-dependent and carries model_limitation. Percent is suppressed
  below base ES $500; all dollar outputs are still computed simulated values.
- Structural output is the frozen peak-exposure book, with observed-day n/CI not
  applicable and source-history counts. Empirical output uses frozen daily MTM
  overlap and 30-day confidence rules. Low-confidence pairs are ineligible as
  headlines. No new correlation calculation or sample-count rule was introduced.
- Budget sensitivity uses the pre-registered multipliers 1/1.25/1.5/2 with existing
  bands and dwell, measured against each 50-day long-run episode's peak-loss
  close. It is read-only and does not modify the headline 2x replay budget.
- Proposals are keyed by run/strategy/kind/trigger tick, superseded when newer,
  expired at GREEN, blocked when born under kill. Reset starts a new run and
  clears pause/what-if scope while retaining kill and audit. Prior-run proposals
  cannot execute. Changed contracts at approval return snapshot_changed.
- Only non-MANUAL controller reductions can produce orders. Fills are explicitly
  simulated at the current model mark, zero fee/slippage, with idempotent client
  ids and before/after reconciliation. Prior reductions inform after_action,
  a separate what-if snapshot; the frozen replay tape remains unchanged.
- Lot defaults are .001 for perps and 1 for options, configurable API assumptions,
  not verified exchange specifications. The checkpoint/tests explicitly set
  GUARDIAN_OPTION_LOT_STEP=.001 for the simulator's fractional BTC options.
- Enforcement defaults suggest. Auto requires GUARDIAN_ALLOW_AUTO and a requested
  auto mode, coverage-valid scale proposals and the preauthorization bound
  (default 20%). Off disables automation but keeps suggestions and explicit user
  controls. MANUAL review is never executable in any mode.
- Gate is advisory/decision-only in **every mode**, including reduce-only signals.
  Every response says forwarded:false and advisory:true. This replaces the
  earlier Claude instruction to record auto entry fills, which conflicted with
  AGENTS' reduce-only rule. Entry forwarding and real trading are not P3 scope.
- Gate tries fixed fractions 1/.75/.5/.25/.1 using existing snapshot functions,
  accepts the largest within strategy/total limits, or vetoes. It supports only
  fully specified current-book instruments and BTC/ETH perps; a pass is scoped to
  its evaluated tick and does not reserve headroom. Reduce-only is bounded by
  remaining same-strategy exposure. Unsupported instruments fail closed.
- Gate uses env-only HMAC secret with no default, raw-byte signing, ±300 seconds,
  streamed 8KB limit and 30 new evaluations/minute/strategy. Canonical-body hash
  protects idempotency conflicts; secrets/signatures/raw bodies are not logged
  or audited. Kill vetoes even an otherwise cached pass.
- SQLite commits state, orders, audit and events together. Audit triggers reject
  edits/deletes and SHA-256 chains detect ordinary tampering; no external trust
  anchor against a database administrator is claimed. Memory rolls back with a
  failed control transaction. Pause/scale approval is serialized and repeated
  successful approval returns the original result.
- WS hello seq equals the resume cursor before missed events; no cursor gaps or
  duplicate persisted events are introduced on reconnect. JSON ping (15s) is a
  keepalive that repeats seq, not a persisted event. Slow clients are closed;
  resume survives restart. Ticks use cached read records; configured 20 ticks/s
  is a soft wall-time target, not a real-time guarantee.
- The explainer is a template fallback. Only the exact facts-derived sentence is
  accepted as optional suggested text; no LLM call or new number generation.

All P2 caveats remain: extreme annualized simulated IV, low-confidence B pairs,
small/zero ES interpretation, late RED in the demo, and no guarantee E reduces
forward ES at every tick. No settings were chosen to rescue those outcomes.

Final P3 review clarification: the approved scale reduces ES95 but does not clear
RED. after_action exposes per-strategy usage/utilization and instantaneous level;
A remains above its own budget in the measured first-RED action. Explanation text
labels amounts as USD of ES95 contribution. Do not say approval “fixes” the risk.
Health warm is true only when every current-preset context is available;
a background worker warms contexts after a checked read-cache load. Wait for it
before stage interaction. The make demo ready banner and CI workflow wiring are
follow-up integration work outside the approved P3 paths. Gate separately labels
RED entry veto state_red and approved-pause veto entries_paused.

## R0 product orientation — 2026-12-11

- Strategy names are demo configuration in apps/web/src/language.ts, not verified
  exchange/source attribution. A/B/C/D/E/MANUAL identifiers remain API keys.
- The frozen replay captures four interpolated market states per day, six hours
  apart. market_state interpolates spot in log space between daily closes and IV
  linearly. There is no independently generated finer path or OHLC history.
- Future Trade chart is a line only, captioned “Model-generated, interpolated
  between daily values”; markers belong on daily points only. No OHLC is inferred.
  Prices API and Trade implementation remain R1/R2 work.
- Main money displays round to whole USD, while underlying API values are intact.
  Correlation remains a signed score; it is not a frequency or percent of days.
- Action summaries accept only finite numeric facts; missing facts yield an
  explicit unavailable message. Audit summaries use event-type templates and keep
  raw payloads behind Technical details. Technical detail sections retain original
  API data for inspection. Unknown events use a generic recorded-activity sentence.
- Risk bars use the reported level, retain over-limit percentages, and show a
  visible limit marker. Missing levels remain neutral rather than implying GREEN.
- R0 retains existing screen structure; the four-screen composition is R3. Replay
  controls now live in the closed Demo controls disclosure. No R1 endpoint exists.

## R1 read-only product adapters

- Preflight attributes the candidate to MANUAL for risk-limit evaluation; the
  isolated structural comparison uses PREFLIGHT so overlap with existing MANUAL
  is visible. It does not record or merge any ledger into the replay book.
- Fractions and lot rounding follow the existing Gate orchestration. Largest
  fitting means largest of the fixed tried fractions, not an optimized size.
- New orders have no observed history: empirical overlap and n in days are null.
  Missing historical data does not turn valid structural ES into low confidence;
  blocking confidence is the existing ES bootstrap assessment for base and order.
- Current RED does not block a read-only what-if; no action is executed, and the
  existing utilisation limits determine fits/too_big. Kill still blocks preflight.
- Prices can inspect an explicit future replay range but never change current
  evaluation or leak into scenarios. Default range ends at current tick.
- E costs reuse the sim report's existing open-premium/daily-theta extraction at
  arbitrary ticks, since the report records cost rows only at peak/spike. This is
  not a new formula and is not a cumulative cost or net-cost-adjusted ES claim.

## R2 Trade and separate paper ledger

- Preflight evaluates each paper entry as a MANUAL candidate; the stored ledger
  remains separate from the frozen replay and is never auto-reduced. Every
  after-trade result is a single-order what-if, excluding previous paper entries.
- The Trade ticket requires a paused replay for stable review. It debounces
  preflight and cancels obsolete requests, hides a verdict immediately on edits,
  and sends the displayed run/tick so the server refuses stale submissions.
- Response-loss retries reuse the same in-memory request key; successful placement
  disables accidental repeat submission for the unchanged draft. No mutation
  retry is automatic. Reloading preserves the ledger on the server.
- Too-big entries require an explicit confirmation dialog and recorded override;
  blocked entries never permit override. Reduce-and-place submits the displayed
  fitting size and the server re-evaluates it at the same run/tick.
- Market fills use the existing guardian_sim.strategies.mark. No fee or slippage
  adjustment is introduced. Chart shows underlying spot samples; option fills
  use the selected instrument model mark, not the displayed underlying price.
- lightweight-charts5.4.0 is locally bundled. Only a LineSeries is imported; point
  markers and crosshair dots are off except explicit daily-point circle markers. No OHLC is inferred.
  Caption discloses model generation, six-hour samples and daily interpolation.
- Required TradingView chart attribution remains a user-selected navigation link
  with inline local SVG; it is not a script/data/font/CDN request. The build guard
  allows only its exact attribution URL prefix as inert text while rejecting
  direct fetch/resource uses even to that origin; a regression proves both sides.
  Apache license/copyright is available locally at /chart-license.txt. There is no
  claim that optional user navigation to TradingView works offline.
- R2 adds Trade alongside the R0 screens. Four-screen consolidation is R3.

## Phase 1 historical marketplace backtest

AlphaTrend BTC uses a long-only 20/50 EMA on finalized five-minute observed bars
with a whole-contract, unleveraged next-open paper execution model. Phase 1 assumes
a 5 bps fee and 2 bps slippage per fill, adverse price-tick rounding, no funding,
and a 365-day crypto year. The balance/P&L formulas, exact period conventions,
run identity, storage, and measured results are recorded in [market data and
backtest assumptions](market-data.md). The frozen risk formula issues are tracked
in [engineering issues](ENGINEERING_ISSUES.md).

## Phase 2 observed historical paper session

The $50,000 default paper account reserves capital on subscription and starts each
instance with a fresh balance. Aligned finalized BTCUSD/ETHUSD observations drive
one forward-only clock. Pausing cancels pending orders and continues marks and
indicator warm-up. Stopping either retains marked exposure or explicitly schedules
a simulated close at the next eligible open. Funding and exchange margin and
liquidation are excluded. See [paper execution and quantitative methodology](historical-paper.md).

## Phase 3 observed-return analysis

Time alignment uses complete UTC buckets, no zero-filling, and a 30-pair engineering threshold. The descriptive matrix exposes per-cell sample sizes. The custom builder allows long-only versioned declarations and excludes intra-instance external cash transfers. See [Phase 3 quantitative methodology](strategy-intelligence.md#returns-correlation-and-overlap).

## AlgoHub P2 Marketplace

- The checkpoint uses the four versioned perpetual strategies already in the registry. Demo creator names are labels. Subscription badges reflect the current paper account. Aggregate subscriber counts require a multi-user Marketplace.
- The initial comparison uses the latest common 90-day UTC window in the locally ingested complete Delta India datasets and the existing strategy defaults. Candles are observed. Orders, fees, slippage and equity are simulated. Funding is excluded. The directory displays the actual period of each latest saved backtest. Sparkline sampling retains both endpoints. Return and drawdown use the full equity series.
- Fit uses each strategy's default paper capital and target allocation in the directory. The detail form uses the user's entered configuration. Fit assumes a fresh long position at the target size with the existing lot, slippage and fee sizing constraints. It measures incremental two-day ES95 on the current paper snapshot and its existing scenarios. It describes the opening exposure of these long/flat strategies. Strategy signals, holding periods and options exposure enter later phases.

## AlgoHub P3 exposure and historical shocks

- The exposure matrix uses the existing dollar Greek conventions and same-asset signed cosine. Aggregated negative vega identifies a separate cross-asset shared short-volatility exposure. The active paper account supports linear perpetuals. Historical BTC options comparison uses model prices, since the recorded tape contains no option prices or IV history.
- The illustrative two-day stress grid applies common BTC/ETH spot moves of ±10% and ±20%, volatility moves of ±10 points, and combined shocks. Grid rows are unweighted sensitivity examples. Existing ES95, Euler attribution and the ladder retain the seeded paper scenario set.
- A shock day is a complete UTC day with an absolute BTC open-to-close move of at least 5%. The test evaluates all qualifying days with 30 prior close-to-close returns. Trend follows the sign of the prior three log returns and uses the observed day's open-to-close move. The options seller is a fresh 10-day, 3% OTM strangle on each shock day. It uses annualized prior 30-day realized volatility held fixed across the day and zero rates. Equal gross reference notional is $10,000. The comparison excludes fees and funding and is a per-day scenario comparison with no overlapping holdings. It does not infer portfolio ES or actual options-trade returns.

## Guardian P1b historical subscription fit

- Use complete common UTC days from matching strategy versions and parameters on recorded Delta India candles. At the same ending time prefer the longest recorded run. Require 30 complete recent days for effective bets and signed Pearson overlap. A qualified shock day can show each strategy's simulated P&L when there is too little overlap history.
- Two-day ES95 uses overlapping windows over the full common history. Each window starts with the chosen capital for each strategy, scaled linearly from its realized backtest return series. Recent ES95 repeats that calculation on the last 30 UTC days. Flag fewer than 60 windows. This measures historical performance and does not re-run lot rounding at every proposed size.
- The baseline is the combined booked capital of unreleased paper subscriptions. Manual positions use the separate current-market check. The historical estimate requires matching strategy results for every included subscription. The separate opening check continues to use current marks and its stress scenarios.
- The sizing ceiling is the largest whole-cent amount within the added ES95 budget. Set `FIT_BUDGET_PCT` to change its default of 25% of the portfolio limit. The form prefills the smaller of the ceiling and available paper capital. ES95 is convex in size, so amounts that pass the budget form a prefix. A hedge can reduce loss before reaching its minimum, so loss itself need not be strictly increasing at every size.

## Recorded Guardian release

- Marketplace sizing uses the same complete shared days for hourly Pearson and simulated two-day ES95. The 30-day estimate is contextual. The default is the equal-risk target capped by the added-loss budget, half the free cash, and twice default capital. An empty book has a capped starter size. Sparse or flat history never authorizes a larger allocation.
- The release uses the 180-day public Delta India recording ending 11 Dec 2026. The demo loads the day before the latest eligible recorded BTC shock and starts AlphaTrend BTC. An ETH subscription can be added before advancing. During replay, the fit engine uses observations through the current cursor.
- Display conversion is pinned at 92.97 INR per USD on 4 Dec 2026 from [Federal Reserve H.10 via FRED](https://fred.stlouisfed.org/data/DEXINUS). Orders, allocations, ledger values and advanced dollar fields remain in the engine's USD units. Conversion is for presentation.
- An explicit recorded shock can produce a paper reduction demonstration even below the normal warning threshold. Approval pauses new entries on the reduced strategies and processes a reduce-only order at the next recorded candle open, with fees and slippage. The review estimate holds market inputs constant. Confirmed fills are recorded separately from that estimate.
- Auto reduction is opt-in on the server and requires choosing auto for the replay action. The TradingView intake accepts only authenticated signals for a paused custom instance on a paused historical session, with duplicate keys returning the original fill receipt. Both use simulated paper execution.

### Accelerated market experience

The offline recording contains 8,064 five-minute Delta India candles per asset from November 13 through December 10, 2026 UTC. The first seven days supply pre-session strategy backtests and paired hourly returns. The next 21 days drive the initial replay. After the observed interval the clock follows a reflected continuation and the UI switches to Market Simulation. Each normal update processes one candle. Faster speeds process every intermediate bar in timestamp order. Hourly chart candles aggregate only the five-minute bars already processed.

BTC and ETH support simulated orders. SOL and XRP share the same clock for market comparisons. Fit reviews pause the shared demonstration for a consistent quote. Approved reductions sell whole contract lots, exclude manual positions and pause the affected strategies. The 95% expected shortfall is scenario-based. Realized executions and marked positions come from the persistent paper ledger.

The Strategy Constellation counts current exposure collisions by asset and direction among active strategies carrying nonzero marked positions, matching the portfolio overview. A group with three strategies counts once. The historical mean weights each valid pair equally. Node sizing is uniform by default. With capital sizing enabled, the coloured disc area is proportional to allocated paper capital and the outer ring stays available for interaction.
