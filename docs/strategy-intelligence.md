# Phase 3 Trading Bot and Guardian Strategy Intelligence

## Run the observed-market demonstration

1. Import or reuse the two finalized five-minute datasets in [historical market data](market-data.md). Ordinary tests use small local fixtures.
2. Run `uv run python scripts/run_phase3_demo.py` from the repository root. The script creates a fresh isolated demo account under the temporary directory, reuses the existing market SQLite dataset and records the measured output as JSON on stdout. `--market` selects a different local market file. `--parent` selects where to create the isolated demo directory. Only the demo backtests are written to the configured market database.
3. In the web app, open **Trading Bot**, load or edit an EMA, RSI, Momentum or Bollinger template, and save a draft. Validate the configuration, save a published version, and run a historical backtest. Compare a run from the Trading Bot or Marketplace, or pick runs directly in **Guardian**.
4. Create a Historical Paper Replay session in **My Strategies**. Subscribe to Marketplace algorithms and activate the published Custom versions with paper capital. Advance the common clock. Select two running instances or choose paper-session mode in Guardian. The simulated execution ledger is shared across both sources. Portfolio and Positions displays the actual underlying paper account.
5. Exit and reopen the local app with the same configured paper DB. Prior drafts, definitions, orders, fills, equity and return marks remain available. The historical clock restarts paused. Synthetic Stress Lab remains separate.

Demo settings were fixed before measuring results. My BTC Momentum Bot uses lookback 24, strict up-cross of 1%, strict down-cross of 0%, 25% allocation and $10,000 initial capital. My ETH RSI Bot uses Wilder RSI 14, oversold down-cross of 30 and exit up-cross of 60, with the same capital and sizing.

## Declarative validation and execution

`guardian_api.custom_rules.CustomConfig` whitelists BTCUSD/ETHUSD at five minutes, up to eight uniquely named indicators and one independent entry and exit condition. The operators are `crosses_above`, `crosses_below`, `above` and `below`. Both rules compare one indicator with a known indicator or a finite numeric threshold. Above/below are strict. Crosses use the previous spread and the current spread. Identifier and value validation rejects unknown references, unsupported operators, invalid thresholds and misordered fast/slow EMA periods for the EMA template. Drafts retain incomplete input. Publication verifies the schema and existence of a sufficiently long complete instrument dataset. The actual backtest also checks requested dates, complete bars and manifest integrity. There is no arbitrary code execution.

- Closing price is the finalized traded candle close. SMA takes the arithmetic mean of the latest N closes. EMA reuses the Marketplace period-mean seed and update weight `2/(N+1)`.
- Momentum uses `close / close_N_bars_ago - 1` and shares the Marketplace calculation. A 1% threshold is represented as `0.01`.
- Bollinger shares the Marketplace arithmetic mean and population deviation. Lower/middle/upper bands are `mean − kσ`, `mean`, and `mean + kσ`. A zero-width window is unavailable for band evaluation.
- RSI seeds the averages over the first N close-to-close gains/losses and then uses Wilder smoothing with weight `1/N`. RSI is `100 − 100/(1 + avgGain/avgLoss)`. An all-flat seed is 50, a zero loss with positive gains is 100, and a zero gain with positive losses is 0.
- Every rule warms through the declared maximum lookback. A crossing also requires a prior valid spread. Missing input prevents the relevant comparison. Batch and sequential inputs reject gaps rather than backfilling them.

`guardian_api.custom_store.CustomStore` stores editable drafts in the additive `custom_drafts` SQLite table in the historical paper DB. Publishing inserts an immutable configuration/hash/version into the existing `paper_definitions` table. Resaving the same canonical configuration reuses its version. The built-in and custom rules implement the existing StrategyRule contract, including the recoverable indicator checkpoint. Draft edits and later published versions cannot change a running instance. Custom backtests and runs remain visible only to the associated local paper store. The current loopback application is single-account.

`guardian_api.marketplace.start_backtest` and `guardian_api.historical_paper.adopt_bar` share `guardian_api.backtest.Execution`. Both use next-open fills, whole contract lots, available capital limits, adverse tick rounding, configurable fees and slippage, and mark-to-market accounting. Market data is never synthesized to fill an observation gap. Activation reserves capital and binds the published version to the selected current session in one transaction. No backtest balance or orders transfer into the account. An independent equivalence fixture checks that identical custom and Marketplace rules yield identical fills and equity.

## Returns, correlation and overlap

- **Returns.** Strategy equity is net of modeled fees and slipped fills. The first mark has no return. With no flow, use `E_t/E_(t−1) − 1`. Intra-instance external capital changes are unsupported. Subscribing moves initial capital into a new instance, and freeing a fully closed position ends that return sequence. Both fund movements stay outside the measured instance returns. Invalid, non-finite and nonpositive starting equity make the interval unavailable.
- **Alignment.** Close marks are integer UTC seconds. A five-minute observation is usable only after the preceding contiguous positive equity mark. The pure `guardian_risk.return_comparison.aggregate` rejects duplicate timestamps and compounds complete 5m groups into UTC hourly or daily buckets with `product(1+r)−1`. Gaps, incomplete first/last periods and invalid observations stay missing. Genuine zero observations are retained. Guardian intersects bucket end timestamps, applies the selected lookback to common coverage and returns actual start/end dates and coverage counts.
- **Compatibility.** Backtests use the same execution model, return interval, configured fee/slippage and, for a shared instrument, the same manifest ID. Different instruments may use compatible observed manifests over their common coverage. Paper series must be from one actual session. Phase 3 does not mix execution modes. A read transaction pins the paper snapshot across all matrix series. Asset returns come from observed BTC/ETH traded closes with no position exposure calculation.
- **Statistics.** Pearson is centered covariance divided by the product of centered standard deviations. Spearman computes Pearson on average ranks for tied observations. Each static coefficient requires at least 30 paired observations. This is an engineering threshold. Constant series return unavailable, including diagonal cells. Rolling estimates use the selected trailing window, label its final timestamp, and omit gaps and constant windows. Chart thinning occurs after full-resolution metrics and retains explicitly unavailable spans. Matrix uses pairwise-complete samples and reports each pair's count. With differing samples the matrix need not be positive semidefinite and is not used as a covariance estimate.
- **Exposure.** Match actual five-minute position marks inside the aligned correlation buckets. Report shared instruments, signed notional and notional/equity at the latest common mark, direction, gross notional concentration, individual and simultaneous invested seconds, same-direction marks and joint negative returns at the selected return frequency. Rebased curves use actual aligned valuations divided by the first aligned valuation × 100. Correlations use periodic returns separately. Position mark overlap is descriptive and uses no option Greeks, score weighting or recommendation.
- **Execution limits.** Fees/slippage are modeled. Funding, margin, liquidation, options, live data, trading credentials and external signal execution are outside Phase 3. An eventual external source can submit a versioned identifier, owner, dataset/timeframe, dated finite equity/returns, cash flows and timestamped position/fill records through the same validated contracts. The existing synthetic TradingView Gate is unchanged and separate.

## Actual observed acceptance

Both [observed Delta India manifests](market-data.md#observed-extraction) contain 51,840 five-minute candles per instrument from June 14 to December 11, 2026, UTC, with exclusive dataset end. Manifest BTC `b646dab1cc4b56443c676dc4a308a19f56dcdd82160a98aec2a5940402402d13`, ETH `60a04ca3c3f3ae5b99a4110c01adf5e978f18bd2bf2bcc96c3fadd9cd7b84fe7`. The 180-day strategy simulations all began at $10,000. IDs for Custom runs are stable within their persisted definition and version. A newly generated demo account has fresh strategy IDs and financially reproducible results.

| Strategy | Source | Ending equity | Net return | Costs | Simulated fills |
| --- | --- | ---: | ---: | ---: | ---: |
| AlphaTrend BTC | Marketplace | $7,988.86 | −20.11% | $1,652.58 | 1,050 |
| AlphaTrend ETH | Marketplace | $8,285.51 | −17.14% | $1,727.05 | 1,044 |
| My BTC Momentum Bot | Custom | $9,687.86 | −3.12% | $673.29 | 390 |
| My ETH RSI Bot | Custom | $8,841.34 | −11.59% | $938.28 | 555 |

Observed run IDs, in table order:

- `bd87c04e4865dbd8d6ac78ee49e1211fc2148917aba099b9ae498ed8c83d4944`
- `75454741154cac5d81db4d9940b4f8d92f217190bb8a1b482bbb9a76576913f8`
- `a06ea8e3d95fee0e590f1221a7cc0d76f9ecb28655132d9a75fbc47331cf04cc`
- `c948b8ffcdafe6ff6a9e092c96db0767d5edd0f8e6141dc7845fbf908573a145`

**Observed historical backtest Pearson matrix.** All cells use 4,319 hourly observations spanning June 14 01:00 through December 11 00:00 UTC. The initial incomplete hour was omitted.

| | AlphaTrend BTC | AlphaTrend ETH | Custom BTC Momentum | Custom ETH RSI |
| --- | ---: | ---: | ---: | ---: |
| AlphaTrend BTC | 1.0000 | 0.7167 | 0.5856 | 0.0201 |
| AlphaTrend ETH | 0.7167 | 1.0000 | 0.4802 | 0.0106 |
| Custom BTC Momentum | 0.5856 | 0.4802 | 1.0000 | 0.0083 |
| Custom ETH RSI | 0.0201 | 0.0106 | 0.0083 | 1.0000 |

AlphaTrend BTC versus Custom BTC Momentum had Pearson **0.5856**, Spearman **0.3166**, and final trailing 24-hour Pearson **0.7218**. Both held BTC concurrently for 4,667 of 51,828 matched five-minute position marks, or **389 h 55 min**. They had 236 joint loss hours and both were flat at the last valid market mark. The separate BTCUSD/ETHUSD asset prices generated hourly return Pearson **0.8780** and Spearman **0.8573** over the same 4,319 intervals.

**Historical Paper Replay.** Activated two Marketplace and two Custom instances with $10,000 capital each in a fresh $50,000 account. Early comparison returned insufficient. After 864 paired bars through June 17 at 00:00 UTC, each instance had 863 five-minute returns and the BTC strategy pair had 71 aligned hourly observations. Its paper Pearson was **0.6901** and Spearman **0.5214**, with 114 five-minute marks simultaneously invested. The final trailing Pearson was unavailable in its constant window. The four instances produced 10, 10, 6 and 8 fills respectively. Final equity **$50,255.68** reconciled to $50,000 initial capital + $298.218 realized P&L + $0 unrealized − $42.534619 fees, with a residual of about $7.28×10⁻¹². Slippage and tick rounding totaled $17.8265, embedded in realized P&L. Reopening the isolated account reproduced exactly its saved session, equity, definitions, and last strategy marks and fill counts.

## Engineering decisions and verification

- Reused the single causal evaluator and paper ledger to preserve sizing, costs, accounting and audit behavior across both origins. An additive draft table allows edits without mutating published or running definitions. The frontend labels each historical run with its end date, observation count and short ID, which distinguishes reruns of the same strategy.
- Used one return series per immutable backtest or session instance. Same-instrument analyses require the same manifest and matching execution assumptions. Complete UTC interval joins preserve zero returns and reject gaps. The descriptive matrix uses each pair's common periods, while the rolling plot requires a complete trailing window. These choices preserve the meaning of the coefficient when strategies warm up at different times.
- Kept the historical perp overlap and the legacy options scenario model independent. Perp evidence comes from recorded positions and returns, and comparison coefficients are deterministic numerical code. [Open legacy issues](ENGINEERING_ISSUES.md) remain tracked with their original baseline evidence.
- The [development checkpoint](DEVELOPMENT_STATUS.md#phase-3-checks) records the exact baseline, final checks, and Chrome walkthrough. The next implementation milestone is a recoverable public-data paper feed using the same ledger.

## Implemented architecture diagrams

**Overview, frontend/API flow, market modes.**

```mermaid
flowchart LR
  UI["Marketplace · Trading Bot · My Strategies · Guardian"] --> API["FastAPI local endpoints"]
  API --> Observed["Imported UTC Delta candles and manifests"]
  API --> Versions["SQLite drafts and immutable strategy definitions"]
  API --> Batch["Historical Backtest"]
  API --> Paper["Historical Paper Replay account"]
  API --> Compare["Guardian aligned-return analysis"]
  Batch --> Compare
  Paper --> Compare
  Legacy["Synthetic Stress Lab"] --> Frozen["Frozen synthetic risk and ledger"]
```

**Creation and validation.**

```mermaid
flowchart LR
  Template["Editable template or independent rule"] --> Draft["Saved draft"]
  Draft --> Rules["Validate identifiers, indicators, operators and sizing"]
  Rules --> Coverage["Check instrument dataset and warm-up"]
  Coverage --> Version["Publish immutable version"]
  Version --> Edit["Edit a separate draft"]
  Edit --> Draft
```

**Batch, mixed-source paper, and accounting.**

```mermaid
flowchart LR
  Definition["Marketplace or Custom version"] --> Shared["Shared Execution.observe"]
  Bars["Historical batch bars"] --> Shared
  Clock["Aligned BTC/ETH paper clock"] --> Shared
  Shared --> Fill["Prior signal fills at next open"]
  Fill --> Account["Mark close and apply realized P&L and costs"]
  Account --> Record["Persist equity, fills and next signal"]
  Record --> Portfolio["Aggregate attributed paper balances"]
```

**Normalization, pair, matrix and exposure.**

```mermaid
flowchart LR
  Series["Series in one compatible mode"] --> Return["Validate periodic net returns"]
  Return --> Compound["Compound complete UTC buckets"]
  Compound --> Align["Intersect timestamps and apply the window"]
  Align --> Pair["Pearson, average-rank Spearman and trailing windows"]
  Pair --> Matrix["Symmetric descriptive matrix with per-cell counts"]
  Align --> Overlap["Match actual 5-minute positions and joint losses"]
```

**CI and measured acceptance.**

```mermaid
flowchart LR
  Change["Local source changes"] --> Check["make check and existing GitHub Actions"]
  Check --> Math["Quantitative references and lifecycle fixtures"]
  Check --> Web["Web tests, TypeScript and offline build"]
  Change --> Frozen["Opt-in frozen replay equality"]
  Change --> Demo["Opt-in observed-market acceptance script"]
  Demo --> Restart["Validate persisted cursor, equity and return history"]
```
