# Current state: R2 dashboard restored — 2026-12-11

At the user's request, reverted R3's simplified four-screen presentation.
Application source exactly matches R2 commit f7dfd98, including Trade and the
separate Overview, Overlap, Preflight, Risk limits, Inbox, Audit, Compare and
Settings screens. R3 remains in Git history (b1126c7,ddfff18,b1f8c51), reverted
through a new commit rather than deleting or resetting history.

API/risk/sim and existing simulated account/ledger data were not changed by this
rollback. No new features or model parameters introduced. Direct browser reload
at127.0.0.1:5174 confirmed restored feature navigation and Overview.

`UV_CACHE_DIR=/tmp/guardian-uv-cache make check` PASS:261 Python tests,2 opt-in
skips,1 existing Starlette warning in111.72s;70 frontend tests in11 files in3.50s.
Ruff/mypy/ESLint/TypeScript/build/offline guard passed. Build942ms;
JS494.69kB /155.83kB gzip. git diff --check clean; app/risk/sim diff from R2 empty.
[Restoration check transcript](r2-restore-make-check.txt).

The historical R2 checkpoint below is current again; its “R3 not started” wording
belongs to that original checkpoint. R3 was implemented and then rolled back.

---

# Guardian R2 checkpoint — 2026-12-11

Trade and the separate simulated paper ledger implemented. R3 not started.
Risk/sim byte-unchanged from p4-complete; no market/strategy parameters tuned.

- Separate SQLite paper_orders with request key, run/tick, symbol/side/size,
  replay-mark fill, preflight snapshot and override flag. Entries are MANUAL
  single-order what-ifs, never merged into replay positions or Guardian orders.
- Server rechecks preflight under the desk lock; blocked refuses even overrides,
  too_big requires explicit confirmation, changed run/tick refuses stale entry.
  Same key/body returns the same fill; changed body conflicts. Restart persists.
  No paper success/refusal/validation emits stream events or Gate decisions.
- Trade: underlying price line, current positions, Buy/Sell ticket, debounced
  preflight, structural overlap with unavailable new-order empirical n in days,
  limit usage, reduction-and-place, explicit override dialog and Your paper orders.
- Locally bundled lightweight-charts5.4.0; no candles/OHLC. Model-generated,
  six-hour, daily-interpolation caption; explicit markers on daily points only,
  ordinary point markers and crosshair dot disabled. Underlying price is clearly
  distinguished from option model fill price. License/copyright served locally.
- Existing stale/claims/numeric/offline/accessibility guards remain. Required
  chart attribution is user-selected navigation only; exact-prefix guard exception
  retains rejection of direct requests or resources even to that origin.

Tests first reproduced absent paper contract/helper, absent Trade APIs/screen,
then chart attribution guard failure. The final marker regression caught the
hover dot on non-daily points and preceded the correction. Backend tests cover
idempotency/conflict, override, stale tick, kill/low-confidence refusal, persistence
and no replay/event leakage, including HTTP failures. Frontend tests cover
confirmed override, debounced stale-verdict removal, duplicate-submit disabling,
line/daily markers/cleanup and Trade axe semantics. No full WCAG audit claimed.

## Measured SIMULATED browser walkthrough

Production preview127.0.0.1:5174, API127.0.0.1:8000, fresh DB
/tmp/guardian-r2/desk.db, seed42/K3000 (6007 scenarios). At tick0:

| Paper entry | Model fill USD | Override | Single-order after-trade ES95 USD |
|---|---:|---|---:|
| BTC buy0.001 | 100156.6358891864 | no | 1606.6113565516987 |
| BTC buy0.25 | 100156.6358891864 | explicitly confirmed | 3324.5281159748547 |
| Reduce0.25 to0.125 and place | 100156.6358891864 | no | 2462.120104216242 |

All three appeared in Your paper orders; base replay positions remained unchanged.
[Recorded ledger evidence](r2-checkpoint.json). Each result excludes earlier paper
entries; there is no cumulative account/risk claim. Then sought tick7: price line
loaded eight samples with daily-marker flags. Reload retained the three entries.
Console sidebar reported No errors/No warnings. Network after reload and Trade
entry showed16 requests, all HTTP/WS127.0.0.1:5174; price31ms, ledger33ms,
preflight143ms on that observation. No external chart/data/font requests observed.
No screenshot/video claim. Browser controls used directly as requested.

The fresh local demo is left paused at7 with kill off; user controls may change it.
The old P4 database was retained. This is local preview, not Docker verification.

## Checks and commits

Final `UV_CACHE_DIR=/tmp/guardian-uv-cache make check` PASS after marker fix:
261 Python tests,2 opt-in skips,1 existing Starlette warning in110.74s;
70 frontend tests in11 files,3.01s. Ruff/mypy/ESLint/TypeScript/build/offline guard
passed. Build807ms; JS494.69kB /155.83kB gzip, CSS20.65kB /5.82kB gzip.
Initial pass before marker correction was also green (Python111.34s/frontend3.22s).
Final transcript: [r2-make-check.txt](r2-make-check.txt).

- 949ab35 — isolated idempotent paper ledger.
- 1a90e82 — HTTP refusal/validation stream-isolation tests.
- 5ccc177 — Trade, line chart, approved dependency and frontend tests.
- 1dc99bc — disable crosshair dot; retain daily markers only.
- Final documentation/evidence recorded separately.

Limits: no compounded paper portfolio, execution costs or exchange forwarding;
preflight uses the frozen current book. Trade requires pause for stable review.
The four-screen Home/Overlap/Activity composition is R3, still unstarted.
Stopped at R2; wait for user direction.

---

# Guardian R1 checkpoint — 2026-12-11

Five read-only API additions implemented; R2 not started. Risk and sim remain
byte-unchanged from p4-complete. No frontend/dependency/ledger work in R1.

- POST /preflight: current-book MANUAL candidate, existing scenarios/snapshot/
  budgets/ladder, fixed descending fractions and lot rounding. Full-order ES
  change, limit usage, largest tried fitting size, structural overlap; new-order
  empirical history explicitly unavailable with n unit days. Kill, low ES
  confidence, invalid coverage, unsupported/expired/sub-lot instruments block.
- GET /prices: inclusive BTC/ETH replay price range, six-hour samples, line only,
  exact model-generated interpolation caption and daily-point marker flags.
- GET /gate/decisions: current-run persisted decisions, no writes.
- /rank and /preview expose E's open premium/signed daily theta using exactly the
  extraction in frozen sim.report; no new formula or cost-adjusted ES claim.
- GET /strategies: configured names/source/description/underlying and active flag;
  demo configuration, not verified exchange attribution.
- New read-only route errors do not append audit/stream events; old endpoints
  retain their existing behavior. Tests cover this including invalid inputs.

Tests first reproduced missing routes, cost fields and preflight contract/helper.
Nine R1 tests pass, including exact snapshot equality, coverage/confidence/kill
blocks, validation, line samples/daily markers, current-run decision filtering,
no persistence changes and costs equal to frozen report extraction.

Measured SIMULATED preflight, seed42/K3000 (6007 scenarios), tick0:
base ES95 $1599.7120924576295. BTC buy .001 fits: after $1606.6113565516987,
change +$6.899264094069167,253.24ms including first tick construction. Buy .25:
after $3324.5281159748547, largest tried fitting .125,243.60ms. Buy2: after
$15398.240280595426, none fits,389.54ms. No orders or events created; constructor
alone persisted its initial run/settings. Full outputs: [r1-checkpoint.json](r1-checkpoint.json).

Limits: new order empirical correlation has no history; largest fitting is among
fixed fractions, not a continuous optimum. E premium is current open-position
premium, not cumulative run cost. Preflight evaluates the frozen book only;
R2 paper ledger stays separate. Current RED can be inspected as an advisory
what-if; existing headroom checks determine fits/too_big. Full R1 contract and
request examples are in [api.md](api.md).

Commits:9ed121f read adapters,1488345 E costs,89a6482 MANUAL preflight;
final docs/evidence recorded separately.

Full `UV_CACHE_DIR=/tmp/guardian-uv-cache make check` PASS:258 Python tests,
2 opt-in skips,1 existing Starlette warning in106.79s. Frontend64 tests in9 files
in2.84s; Ruff/mypy/ESLint/TypeScript/build/offline guard passed. Production build
587ms; JS306.72kB /94.18kB gzip. Frozen risk/sim diff and git diff --check empty.
[Full check transcript](r1-make-check.txt). Stopped at R1; wait for user direction.

---

# Guardian R0 checkpoint — 2026-12-11

R0 frontend orientation completed; checks recorded below. R1 is not started.
The order-rule amendment is commit 656a054; frontend and documentation follow
in a separate commit. Risk and sim byte-unchanged from p4-complete.

- Finite-fact action templates, plain audit summaries, whole-dollar main money,
  strategy name configuration and vocabulary updates.
- Level-coloured utilisation bars with visible limit marker and actual over-limit
  usage; no green display for a RED strategy. Missing levels are neutral.
- Replay controls moved into a closed, keyboard-accessible Demo controls disclosure.
- Existing confirmation, MANUAL protection, low-confidence, D/E caveats, stale-data,
  claims/numeric/offline guards and accessibility tests retained.
- Price finding: six-hour captured states, interpolated between daily values;
  no finer independent path or real OHLC. Future Trade line must carry the exact
  model-generated/interpolation caption and daily-point markers only.
- API gaps: no /prices, /preflight, /strategies or Gate decision list; E costs still
  unavailable. These remain R1. No paper ledger or entry execution added in R0.

Full `UV_CACHE_DIR=/tmp/guardian-uv-cache make check` PASS: Python249 passed,
2 opt-in skips,1 existing Starlette warning in115.02s; frontend64 tests in9 files
in3.07s; Ruff/mypy/ESLint/TypeScript/build/offline guard passed. Build968ms;
JS306.72kB /94.18kB gzip; CSS20.33kB /5.73kB gzip. No dependency added.
Tests first: new regression suite failed on the absent language/usage helpers,
then passed after implementation; existing component tests updated for display
labels, preserving safety/confirmation assertions. Drawer regression added.
The rule commit is checked separately from a git-archive snapshot. Final commit
verification results are reported in the checkpoint response. Historical P3 status
below was superseded by the accepted P4 record in apps/web/STATUS.md.

---

# Guardian status — P3 checkpoint

2026-12-11. P3 implemented in apps/api, tests and docs. No edits to risk/sim
since p2-complete (`3239da22f19574ca3797b07f653a162bb10e5aae`). P4 not started.
The existing Claude project chat reviewed the measured evidence and reported
“P3 is accepted” after receiving passing checks and full-size artifact equality
results. Final checks passed; p3-complete is created on the final documentation commit.

## P3 delivered

- Portfolio, empirical/structural collisions, preview/rank, budget sensitivity,
  replay controls and resumable WebSocket, intervention review/approval,
  simulated reduce-only executor, settings/kill, authenticated advisory Gate,
  SQLite persistence and append-only verified audit; template explainer.
- JSON-only read cache keyed by source/artifact digest, startup equality refusal,
  background risk-context warm-up and /health warm readiness. No live trading.
- Tests first reproduced and fixed backwards resume seq, wrong-preset restart,
  old-run approval, transaction memory rollback and concurrent tick reads.
- Module commits so far: 6da2445 store, 90dda7a adapter, 13e986c atomic store,
  c5775cc checked read cache, d3d0b48 controller, 923fb12 advisory Gate.
  HTTP integration: 01f7081. Final documentation/tag commit follows.
- API contracts/examples: [api.md](api.md). Full computed simulated evidence:
  [p3-checkpoint.json](p3-checkpoint.json), including final_review_proof.

## P3 measured checkpoint — SIMULATED

Seed42, K3000 per stochastic source, 6007 scenarios per tick. Every ES95 and
ladder exactly matches the frozen report: demo280/280, long_run600/600. Dedicated
opt-in artifact pytest: 2 passed over all880 ticks. Final review make check passed
249 tests, 2 opt-in skips, ruff/mypy and web lint/typecheck/build (latest run 110.78s pytest).
The two skipped tests were run separately with canonical K3000 artifacts and passed.
One existing Starlette/httpx deprecation warning remains.

| Checkpoint | Computed outcome |
|---|---|
| First RED | tick100, 2026-01-30 06:00 UTC, ES95 $4331.690816 |
| Proposal | A scale0.6478270223; ES95 contribution $2008.555364 / $1066.474728 budget |
| Approval | two option buy reductions, .176 each from .5 to .324; reduce-only/reconciled |
| Repeat approve | 200 Idempotent-Replay:true, same orders |
| After-action what-if | ES95 $3624.679328, still RED; A utilization122.0417%, RED |
| Frozen stream | unchanged by fills/after_action |
| Gate tick0 buy BTC-PERP A | .001 pass .001; .25 scale .062; 2 veto0 no_headroom |
| Gate safety | RED veto state_red; kill veto kill_switch; advisory:true, forwarded:false |
| Audit | original checkpoint125 rows valid, valid again after restart; two orders retained |
| Long A/C | rho calm .995620480453, stress .967047080176; n54/35/60 days, CIs in JSON |

Local timings: derive/verify25.52s demo +55.52s long; checked cache save+fresh
load .130s/.254s; cached portfolio mean .97ms; Gate pass84.6ms, scale323.5ms,
veto417.9ms. Stream requested20 ticks/s, observed18.59/s for20 ticks with zero
repricing calls (throwing stub enforced). Entire measured checkpoint97.34s.
These are observed timings, not fixed acceptance figures or real-time guarantees.

## Retained limits and handoff

- Approval reduces risk but does not clear RED; show before/after and per-strategy
  utilization, and say another action may be needed. No model/solver change.
- RED is late relative to Jan26 loss; no prediction claim. All P2 caveats below
  remain, including extreme IV, low-confidence B pairs and conditional E benefit.
- Management API is local, single-user/single-worker. Gate has HMAC; it never
  forwards or creates orders, even in auto. MANUAL is never reduced.
- Context warm-up is background work after a checked cache load; wait for
  /health warm:true before demo clicks. Wiring make demo's ready banner requires
  a later infra/Makefile integration pass; those files are outside P3 scope.
- P4 brief and known contract gaps preserved in [P4_HANDOFF.md](P4_HANDOFF.md);
  not started.
- P7: wire make demo readiness to /health warm:true and the opt-in880-tick acceptance command into nightly/release CI. Existing
  workflow YAML was outside this phase's allowed paths and is unchanged.
- P6 pre-registration from review: an offline with/without Guardian comparison
  approves scale proposals at trigger ticks and carries each scale until GREEN;
  compute/cache both series using existing functions before making any claim.
  This is a future task, not an endpoint or measured result in P3.
- Stop at P3 checkpoint and wait for user direction; do not start P4 automatically.

---

# Historical P2 checkpoint (retained)

2026-12-11. Implementation commit `c63104e`; final documentation/tag commit follows.
Tag `p2-complete` is created after final review. P1.1 remains unchanged.

## Done / checks

- Direct Claude review loop is operational in the existing project conversation.
- Registered EWMA labels, diagnostic warnings, live-expiry guard, E, day-based
  empirical statistics, structural output, peak/spike ranking and full report implemented.
- Tests first; separate commits. `make check`: 229 passed, one existing Starlette warning;
  ruff, strict mypy, web lint/typecheck/build passed. Risk code unchanged from p1.1.
- P1 exact regression remains 12538.743697680819 / D -15.3120553585% / C +46.5252061363%.
- Five tests added since 224-test checkpoint. Existing assertions updated for new definitions.
- Risk coverage last measured at p1.1: 98%; no risk source changed in this pass.
- Every artifact below is SIMULATED, seed42, K3000 per source (6007 total scenarios).
- No threshold/market/strategy fitting after measurement. No unrecorded assumptions.

## Important limitations / next

- RED is late in the demo. No successful early-intervention claim is supported.
- Structural A/B overlap is low. Do not claim high A/B overlap or empirical jump.
- E reduces peak ES but adds spike-close ES; C can reduce spike-close ES.
- Empirical B pairs are low confidence even in long_run. Demo all pairs are LC.
- Very high simulated IV remains a known model limitation. No numerical Dec8 IV range
  is available; fresh public testnet probe failed DNS. No calibration was done.
- The ES-drop warning is a diagnostic, not an ES floor; zero ES can be legitimate.
- Existing legacy scripts/run_replay.py contains stale measurement metadata; it was
  outside simulator-only scope. Use the canonical package CLI below. Fix wrapper in
  a separately authorized integration pass; do not present its old baseline label.
- At this historical P2 checkpoint P3 had not started; see current P3 status above.

## Commands

`UV_CACHE_DIR=/tmp/guardian-uv-cache make check`

`uv run python -m guardian_sim.report --json /tmp/guardian-p2-final-demo.json`

`uv run python -m guardian_sim.report --preset long_run --json /tmp/guardian-p2-final-long.json`

`make setup`, `make demo` remain existing workspace commands.
Legacy `make replay`/`make seed` route through the historical wrapper noted above.

## Expiry / ES diagnosis

The original Jan27 00:00 options had 6.25 days remaining, positive time value,
and a two-day horizon. They were not expired. New rules preserve every captured
option for at least horizon plus six hours (2.25 days), with atomic rolls.
The full revised replay has an ES203.62->0 drop at Jan28 12->18 UTC despite
identical positions and scenarios. Gross changes +0.6819%, life6.75->6.5days,
BTC IV1.8073->1.9711; raw tail mean -76.31. Existing zero floor is retained.
Review approved a diagnostic instead of the false continuity invariant. The
old RED-before-peak fixture assertion is replaced by explicit signed lead time.

## Final measured checkpoint

## calm_to_spike — SIMULATED

### Regimes and IV

| Calm | Normal | Stress |
|---:|---:|---:|
| 30.00% | 35.71% | 34.29% |

Registered baseline: EWMA half-life 1d; prior-30d rolling median; 14d warm-up.

IV is annualized fraction; min/median/max:

| Regime | Underlying | Min | Median | Max |
|---|---|---:|---:|---:|
| calm | BTC | 0.3267 | 0.6491 | 2.0336 |
| calm | ETH | 0.4678 | 0.7398 | 1.5826 |
| normal | BTC | 0.3262 | 1.2823 | 2.1349 |
| normal | ETH | 0.4822 | 0.9196 | 1.9489 |
| stress | BTC | 0.3542 | 1.3904 | 2.2748 |
| stress | ETH | 0.4949 | 1.2348 | 1.8914 |

### ES95, Jan24–27 UTC

| Timestamp | ES95 ($) | Level |
|---|---:|---|
| 2026-01-24T00:00:00+00:00 | 1815.659202 | GREEN |
| 2026-01-24T06:00:00+00:00 | 1555.773375 | GREEN |
| 2026-01-24T12:00:00+00:00 | 1769.506074 | GREEN |
| 2026-01-24T18:00:00+00:00 | 1999.731824 | GREEN |
| 2026-01-25T00:00:00+00:00 | 2237.502999 | GREEN |
| 2026-01-25T06:00:00+00:00 | 2046.019616 | GREEN |
| 2026-01-25T12:00:00+00:00 | 1845.395635 | GREEN |
| 2026-01-25T18:00:00+00:00 | 1634.791540 | GREEN |
| 2026-01-26T00:00:00+00:00 | 1488.625823 | GREEN |
| 2026-01-26T06:00:00+00:00 | 1088.639045 | GREEN |
| 2026-01-26T12:00:00+00:00 | 796.724313 | GREEN |
| 2026-01-26T18:00:00+00:00 | 499.795724 | GREEN |
| 2026-01-27T00:00:00+00:00 | 206.712905 | GREEN |
| 2026-01-27T06:00:00+00:00 | 925.098773 | GREEN |
| 2026-01-27T12:00:00+00:00 | 920.479169 | GREEN |
| 2026-01-27T18:00:00+00:00 | 912.400563 | GREEN |

### Rankings and candidate costs

peak: 2026-01-11T00:00:00+00:00; base ES $1607.645939.

| Rank | Candidate | Change ($) | Change (%) | ES after ($) |
|---:|---|---:|---:|---:|
| 1 | E | -161.417698 | -10.0406% | 1446.228241 |
| 2 | D | +2392.634580 | +148.8285% | 4000.280519 |
| 3 | C | +2565.387084 | +159.5741% | 4173.033023 |

E open premium $1654.48; theta/day $-82.93.

spike: 2026-01-27T00:00:00+00:00; base ES $206.712905.

| Rank | Candidate | Change ($) | Change (%) | ES after ($) |
|---:|---|---:|---:|---:|
| 1 | C | -206.712905 | -100.0000% | 0.000000 |
| 2 | E | +232.942415 | +112.6889% | 439.655320 |
| 3 | D | +2244.043777 | +1085.5848% | 2450.756683 |

E open premium $2404.91; theta/day $-281.08.

E cumulative gross premiums paid across rolls: $39558.47 (not net P&L).

path-dependent; static scenario engine cannot represent trend-following convexity; not a hedge.

Net dated shock replay (same days at both ranking points):

| Day | Candidate | Base loss ($) | With candidate ($) | Change ($) | Change (%) |
|---|---|---:|---:|---:|---:|
| 2026-01-26 | E | 4471.23 | -418.88 | -4890.11 | -109.37% |
| 2026-01-28 | E | 2453.97 | -667.62 | -3121.59 | -127.21% |
| 2026-02-01 | E | 1764.92 | -1828.95 | -3593.87 | -203.63% |
| 2026-01-26 | D | 4471.23 | 3561.24 | -909.99 | -20.35% |
| 2026-01-28 | D | 2453.97 | 3886.62 | +1432.65 | +58.38% |
| 2026-02-01 | D | 1764.92 | -3392.75 | -5157.67 | -292.23% |
| 2026-01-26 | C | 4471.23 | 8797.18 | +4325.95 | +96.75% |
| 2026-01-28 | C | 2453.97 | 4783.73 | +2329.76 | +94.94% |
| 2026-02-01 | C | 1764.92 | 4638.15 | +2873.23 | +162.80% |

### Empirical correlations — n in full overlap days

Two-day block bootstrap, seeded, 1000 replicates; low confidence if ANY regime
has fewer than 30 days. LC rows are diagnostic only, excluded from headlines.

| Pair | n calm/normal/stress days | Calm rho [95% CI] | Stress rho [95% CI] | Jump [95% CI] | LC |
|---|---|---|---|---|---|
| A/B | 8/4/8 | -0.812 [-0.978,+0.271] | -0.454 [-0.997,+0.791] | +0.358 [-0.792,+1.491] | True |
| A/C | 20/25/24 | +0.983 [+0.944,+0.996] | +0.976 [+0.931,+0.993] | -0.006 [-0.054,+0.033] | True |
| A/D | 20/25/24 | -0.058 [-0.533,+0.452] | -0.019 [-0.516,+0.413] | +0.039 [-0.687,+0.741] | True |
| A/E | 20/25/24 | -0.913 [-0.985,-0.671] | -0.935 [-0.981,-0.859] | -0.022 [-0.258,+0.082] | True |
| A/MANUAL | 20/25/24 | +0.059 [-0.382,+0.468] | -0.033 [-0.425,+0.449] | -0.092 [-0.743,+0.522] | True |
| B/C | 8/4/8 | -0.817 [-0.964,+0.632] | -0.447 [-0.991,+0.777] | +0.370 [-1.170,+1.516] | True |
| B/D | 8/4/8 | -0.249 [-0.966,+0.584] | +0.245 [-0.991,+0.971] | +0.494 [-1.093,+1.551] | True |
| B/E | 8/4/8 | +0.581 [-0.830,+0.956] | +0.445 [-0.849,+0.995] | -0.135 [-1.533,+1.370] | True |
| B/MANUAL | 8/4/8 | +0.442 [-0.312,+0.981] | -0.476 [-0.980,+0.894] | -0.918 [-1.694,+0.495] | True |
| C/D | 20/25/24 | -0.164 [-0.561,+0.322] | -0.063 [-0.541,+0.407] | +0.101 [-0.614,+0.804] | True |
| C/E | 20/25/24 | -0.940 [-0.988,-0.786] | -0.962 [-0.993,-0.926] | -0.022 [-0.179,+0.039] | True |
| C/MANUAL | 20/25/24 | +0.101 [-0.310,+0.501] | -0.006 [-0.478,+0.535] | -0.107 [-0.799,+0.505] | True |
| D/E | 20/25/24 | +0.259 [-0.143,+0.660] | +0.202 [-0.255,+0.635] | -0.057 [-0.706,+0.491] | True |
| D/MANUAL | 20/25/24 | -0.510 [-0.954,+0.089] | -0.730 [-0.936,-0.121] | -0.220 [-0.894,+0.523] | True |
| E/MANUAL | 20/25/24 | -0.000 [-0.512,+0.485] | -0.010 [-0.520,+0.491] | -0.010 [-0.681,+0.718] | True |

### Structural scenario correlations at peak

Observed n in days = N/A. Hypothetical two-day scenarios are not independent observed days.
Source history-day counts: {'calm': 32, 'normal': 25, 'stress': 8}.

| Pair | Calm rho | Stress rho | Jump | Cosine | Score | Observed days |
|---|---:|---:|---:|---:|---:|---|
| A/B | +0.1595 | +0.0795 | -0.0800 | +0.0000 | 0.0876 | N/A |
| A/C | +0.9878 | +0.9870 | -0.0008 | +0.9953 | 0.9889 | N/A |
| A/D | -0.9053 | -0.8630 | +0.0423 | -0.9680 | 0.0000 | N/A |
| A/MANUAL | -0.9053 | -0.8630 | +0.0423 | -0.9680 | 0.0000 | N/A |
| B/C | +0.1497 | +0.0465 | -0.1032 | +0.0000 | 0.0682 | N/A |
| B/D | -0.0928 | +0.0987 | +0.1914 | +0.0000 | 0.0493 | N/A |
| B/MANUAL | -0.0928 | +0.0987 | +0.1914 | +0.0000 | 0.0493 | N/A |
| C/D | -0.9559 | -0.9317 | +0.0242 | -0.9878 | 0.0000 | N/A |
| C/MANUAL | -0.9559 | -0.9317 | +0.0242 | -0.9878 | 0.0000 | N/A |
| D/MANUAL | +1.0000 | +1.0000 | +0.0000 | +1.0000 | 1.0000 | N/A |

### Ladder transitions and lead time

| UTC timestamp | Level | ES95 ($) |
|---|---|---:|
| 2026-01-05T06:00:00+00:00 | GREEN | 1599.71 |
| 2026-01-30T06:00:00+00:00 | RED | 4331.69 |
| 2026-02-02T12:00:00+00:00 | AMBER | 2763.03 |
| 2026-02-03T06:00:00+00:00 | RED | 3576.99 |
| 2026-02-06T00:00:00+00:00 | AMBER | 2759.20 |
| 2026-02-06T06:00:00+00:00 | RED | 4988.67 |
| 2026-02-19T06:00:00+00:00 | AMBER | 2517.05 |
| 2026-02-20T06:00:00+00:00 | RED | 5150.98 |
| 2026-02-25T18:00:00+00:00 | AMBER | 2704.16 |
| 2026-02-26T06:00:00+00:00 | RED | 3258.51 |

Lead time refers to FIRST exact state versus GLOBAL peak-loss CLOSE, not event-specific prediction.

```json
{
  "simulated": true,
  "peak_loss_day": "2026-01-26",
  "peak_loss_close": "2026-01-27T00:00:00+00:00",
  "amber": {
    "ts": "2026-02-02T12:00:00+00:00",
    "hours_before_peak_close": -156.0
  },
  "red": {
    "ts": "2026-01-30T06:00:00+00:00",
    "hours_before_peak_close": -78.0
  }
}
```

### Diagnostics (never suppressed)

```json
[
  {
    "simulated": true,
    "index": 94,
    "ts": "2026-01-28T18:00:00+00:00",
    "kind": "ES_DROP_DIAGNOSTIC",
    "previous_es95": 203.61891099937498,
    "current_es95": 0.0,
    "raw_tail_mean": -76.312756697144,
    "gross_change_pct": 0.0068187138597493036,
    "iv_change": {
      "BTC": 0.16382419454200092,
      "ETH": 0.20490913416540524
    },
    "remaining_life_days": {
      "previous": [
        6.75,
        6.75
      ],
      "current": [
        6.5,
        6.5
      ]
    },
    "coverage_valid": true,
    "current_book_previous_market_es95": 203.61891099937498,
    "current_book_current_market_es95": 0.0,
    "counterfactual_note": "same current book/scenarios; previous vs current market includes time and price changes"
  }
]
```

### Observational local timings

```json
{
  "simulated": true,
  "mean_ms": 87.35368555654921,
  "p95_ms": 93.546858317859,
  "max_ms": 281.1142499849666
}
```

## long_run — SIMULATED

### Regimes and IV

| Calm | Normal | Stress |
|---:|---:|---:|
| 36.67% | 23.33% | 40.00% |

Registered baseline: EWMA half-life 1d; prior-30d rolling median; 14d warm-up.

IV is annualized fraction; min/median/max:

| Regime | Underlying | Min | Median | Max |
|---|---|---:|---:|---:|
| calm | BTC | 0.3267 | 0.4680 | 2.4015 |
| calm | ETH | 0.3837 | 0.5735 | 1.6615 |
| normal | BTC | 0.3262 | 1.3064 | 3.0000 |
| normal | ETH | 0.4308 | 0.9210 | 1.9489 |
| stress | BTC | 0.3542 | 1.7329 | 3.0000 |
| stress | ETH | 0.4949 | 1.2972 | 2.0433 |

### ES95, Jan24–27 UTC

| Timestamp | ES95 ($) | Level |
|---|---:|---|
| 2026-01-24T00:00:00+00:00 | 1815.659202 | GREEN |
| 2026-01-24T06:00:00+00:00 | 1555.773375 | GREEN |
| 2026-01-24T12:00:00+00:00 | 1769.506074 | GREEN |
| 2026-01-24T18:00:00+00:00 | 1999.731824 | GREEN |
| 2026-01-25T00:00:00+00:00 | 2237.502999 | GREEN |
| 2026-01-25T06:00:00+00:00 | 2046.019616 | GREEN |
| 2026-01-25T12:00:00+00:00 | 1845.395635 | GREEN |
| 2026-01-25T18:00:00+00:00 | 1634.791540 | GREEN |
| 2026-01-26T00:00:00+00:00 | 1488.625823 | GREEN |
| 2026-01-26T06:00:00+00:00 | 1088.639045 | GREEN |
| 2026-01-26T12:00:00+00:00 | 796.724313 | GREEN |
| 2026-01-26T18:00:00+00:00 | 499.795724 | GREEN |
| 2026-01-27T00:00:00+00:00 | 206.712905 | GREEN |
| 2026-01-27T06:00:00+00:00 | 925.098773 | GREEN |
| 2026-01-27T12:00:00+00:00 | 920.479169 | GREEN |
| 2026-01-27T18:00:00+00:00 | 912.400563 | GREEN |

### Rankings and candidate costs

peak: 2026-01-11T00:00:00+00:00; base ES $1607.645939.

| Rank | Candidate | Change ($) | Change (%) | ES after ($) |
|---:|---|---:|---:|---:|
| 1 | E | -161.417698 | -10.0406% | 1446.228241 |
| 2 | D | +2392.634580 | +148.8285% | 4000.280519 |
| 3 | C | +2565.387084 | +159.5741% | 4173.033023 |

E open premium $1654.48; theta/day $-82.93.

spike: 2026-01-27T00:00:00+00:00; base ES $206.712905.

| Rank | Candidate | Change ($) | Change (%) | ES after ($) |
|---:|---|---:|---:|---:|
| 1 | C | -206.712905 | -100.0000% | 0.000000 |
| 2 | E | +232.942415 | +112.6889% | 439.655320 |
| 3 | D | +2244.043777 | +1085.5848% | 2450.756683 |

E open premium $2404.91; theta/day $-281.08.

E cumulative gross premiums paid across rolls: $103763.31 (not net P&L).

path-dependent; static scenario engine cannot represent trend-following convexity; not a hedge.

Net dated shock replay (same days at both ranking points):

| Day | Candidate | Base loss ($) | With candidate ($) | Change ($) | Change (%) |
|---|---|---:|---:|---:|---:|
| 2026-05-07 | E | 4802.32 | 359.70 | -4442.62 | -92.51% |
| 2026-01-26 | E | 4471.23 | -418.88 | -4890.11 | -109.37% |
| 2026-05-08 | E | 4152.33 | 2146.05 | -2006.28 | -48.32% |
| 2026-05-07 | D | 4802.32 | -441.97 | -5244.30 | -109.20% |
| 2026-01-26 | D | 4471.23 | 3561.24 | -909.99 | -20.35% |
| 2026-05-08 | D | 4152.33 | 13697.48 | +9545.15 | +229.87% |
| 2026-05-07 | C | 4802.32 | 8477.80 | +3675.48 | +76.54% |
| 2026-01-26 | C | 4471.23 | 8797.18 | +4325.95 | +96.75% |
| 2026-05-08 | C | 4152.33 | 6624.81 | +2472.48 | +59.54% |

### Empirical correlations — n in full overlap days

Two-day block bootstrap, seeded, 1000 replicates; low confidence if ANY regime
has fewer than 30 days. LC rows are diagnostic only, excluded from headlines.

| Pair | n calm/normal/stress days | Calm rho [95% CI] | Stress rho [95% CI] | Jump [95% CI] | LC |
|---|---|---|---|---|---|
| A/B | 15/7/20 | +0.004 [-0.398,+0.499] | -0.075 [-0.413,+0.399] | -0.079 [-0.660,+0.517] | True |
| A/C | 54/35/60 | +0.996 [+0.985,+0.999] | +0.967 [+0.942,+0.984] | -0.029 [-0.054,-0.008] | False |
| A/D | 54/35/60 | -0.477 [-0.780,-0.071] | +0.075 [-0.281,+0.419] | +0.552 [-0.034,+1.040] | False |
| A/E | 54/35/60 | -0.986 [-0.995,-0.953] | -0.837 [-0.930,-0.735] | +0.149 [+0.049,+0.252] | False |
| A/MANUAL | 54/35/60 | +0.328 [-0.210,+0.717] | -0.450 [-0.652,-0.173] | -0.778 [-1.262,-0.165] | False |
| B/C | 15/7/20 | +0.081 [-0.299,+0.578] | -0.036 [-0.409,+0.432] | -0.118 [-0.715,+0.508] | True |
| B/D | 15/7/20 | -0.275 [-0.705,+0.061] | -0.162 [-0.750,+0.392] | +0.114 [-0.548,+0.806] | True |
| B/E | 15/7/20 | -0.210 [-0.696,+0.157] | +0.108 [-0.446,+0.535] | +0.318 [-0.358,+0.967] | True |
| B/MANUAL | 15/7/20 | +0.128 [-0.324,+0.641] | -0.527 [-0.873,+0.010] | -0.655 [-1.310,+0.032] | True |
| C/D | 54/35/60 | -0.473 [-0.788,-0.055] | -0.058 [-0.398,+0.309] | +0.415 [-0.148,+0.908] | False |
| C/E | 54/35/60 | -0.990 [-0.996,-0.964] | -0.906 [-0.954,-0.854] | +0.084 [+0.029,+0.135] | False |
| C/MANUAL | 54/35/60 | +0.365 [-0.143,+0.737] | -0.471 [-0.700,-0.166] | -0.836 [-1.303,-0.233] | False |
| D/E | 54/35/60 | +0.494 [+0.094,+0.802] | +0.303 [-0.069,+0.593] | -0.190 [-0.685,+0.293] | False |
| D/MANUAL | 54/35/60 | -0.310 [-0.839,+0.426] | +0.041 [-0.508,+0.501] | +0.351 [-0.635,+1.043] | False |
| E/MANUAL | 54/35/60 | -0.352 [-0.721,+0.153] | +0.462 [+0.100,+0.712] | +0.815 [+0.156,+1.269] | False |

### Structural scenario correlations at peak

Observed n in days = N/A. Hypothetical two-day scenarios are not independent observed days.
Source history-day counts: {'calm': 32, 'normal': 25, 'stress': 8}.

| Pair | Calm rho | Stress rho | Jump | Cosine | Score | Observed days |
|---|---:|---:|---:|---:|---:|---|
| A/B | +0.1595 | +0.0795 | -0.0800 | +0.0000 | 0.0876 | N/A |
| A/C | +0.9878 | +0.9870 | -0.0008 | +0.9953 | 0.9889 | N/A |
| A/D | -0.9053 | -0.8630 | +0.0423 | -0.9680 | 0.0000 | N/A |
| A/MANUAL | -0.9053 | -0.8630 | +0.0423 | -0.9680 | 0.0000 | N/A |
| B/C | +0.1497 | +0.0465 | -0.1032 | +0.0000 | 0.0682 | N/A |
| B/D | -0.0928 | +0.0987 | +0.1914 | +0.0000 | 0.0493 | N/A |
| B/MANUAL | -0.0928 | +0.0987 | +0.1914 | +0.0000 | 0.0493 | N/A |
| C/D | -0.9559 | -0.9317 | +0.0242 | -0.9878 | 0.0000 | N/A |
| C/MANUAL | -0.9559 | -0.9317 | +0.0242 | -0.9878 | 0.0000 | N/A |
| D/MANUAL | +1.0000 | +1.0000 | +0.0000 | +1.0000 | 1.0000 | N/A |

### Ladder transitions and lead time

| UTC timestamp | Level | ES95 ($) |
|---|---|---:|
| 2026-01-05T06:00:00+00:00 | GREEN | 1599.71 |
| 2026-01-30T06:00:00+00:00 | RED | 4331.69 |
| 2026-02-02T12:00:00+00:00 | AMBER | 2763.03 |
| 2026-02-03T06:00:00+00:00 | RED | 3576.99 |
| 2026-02-06T00:00:00+00:00 | AMBER | 2759.20 |
| 2026-02-06T06:00:00+00:00 | RED | 4988.67 |
| 2026-02-19T06:00:00+00:00 | AMBER | 2517.05 |
| 2026-02-20T06:00:00+00:00 | RED | 5150.98 |
| 2026-04-01T06:00:00+00:00 | AMBER | 2240.78 |
| 2026-04-03T06:00:00+00:00 | RED | 4204.65 |
| 2026-04-14T00:00:00+00:00 | AMBER | 2719.41 |
| 2026-04-15T06:00:00+00:00 | RED | 3483.81 |
| 2026-05-08T00:00:00+00:00 | AMBER | 2619.50 |
| 2026-05-08T06:00:00+00:00 | RED | 3238.25 |
| 2026-05-11T06:00:00+00:00 | AMBER | 2022.48 |
| 2026-05-12T06:00:00+00:00 | GREEN | 1827.69 |
| 2026-05-15T06:00:00+00:00 | RED | 3679.83 |
| 2026-05-18T06:00:00+00:00 | AMBER | 2296.62 |
| 2026-05-18T18:00:00+00:00 | RED | 3556.86 |
| 2026-05-28T12:00:00+00:00 | AMBER | 2841.71 |
| 2026-05-29T00:00:00+00:00 | RED | 3562.32 |

Lead time refers to FIRST exact state versus GLOBAL peak-loss CLOSE, not event-specific prediction.

```json
{
  "simulated": true,
  "peak_loss_day": "2026-05-07",
  "peak_loss_close": "2026-05-08T00:00:00+00:00",
  "amber": {
    "ts": "2026-02-02T12:00:00+00:00",
    "hours_before_peak_close": 2268.0
  },
  "red": {
    "ts": "2026-01-30T06:00:00+00:00",
    "hours_before_peak_close": 2346.0
  }
}
```

### Diagnostics (never suppressed)

```json
[
  {
    "simulated": true,
    "index": 94,
    "ts": "2026-01-28T18:00:00+00:00",
    "kind": "ES_DROP_DIAGNOSTIC",
    "previous_es95": 203.61891099937498,
    "current_es95": 0.0,
    "raw_tail_mean": -76.312756697144,
    "gross_change_pct": 0.0068187138597493036,
    "iv_change": {
      "BTC": 0.16382419454200092,
      "ETH": 0.20490913416540524
    },
    "remaining_life_days": {
      "previous": [
        6.75,
        6.75
      ],
      "current": [
        6.5,
        6.5
      ]
    },
    "coverage_valid": true,
    "current_book_previous_market_es95": 203.61891099937498,
    "current_book_current_market_es95": 0.0,
    "counterfactual_note": "same current book/scenarios; previous vs current market includes time and price changes"
  }
]
```

### Observational local timings

```json
{
  "simulated": true,
  "mean_ms": 88.94190215942217,
  "p95_ms": 95.29364438640187,
  "max_ms": 177.21887500374578
}
```

## Final review disposition

Claude's existing project chat received the measured checkpoint and visibly agreed
on 2026-12-11 to tag p2-complete, record the gaps, and freeze the simulator. Its
prose reused an older A/C stress value; the tables above contain the final computed
values (.99562048 calm / .96704708 stress on long_run), which take precedence.
The browser window became unavailable after that visible freeze agreement; no
claim is made that a subsequent final notification was sent. P3/P4 were not started.

The review loop completed: scoped proposal -> implementation -> failing/passing
tests -> measured evidence -> reviewer feedback -> corrected assumptions/freeze.
No further market/strategy calibration or risk changes were made.

## Guardian full build checkpoint P1b

Historical portfolio fit is available in the Marketplace directory and subscription
form. It shows overlap separately from standalone risk, with full and recent
history, an equal-risk comparison, and a default size based on the added-loss budget.

The next checkpoint is P2, covering the demo clock, seeded account, INR display,
and additional Marketplace strategies.

## Guardian recorded demo release

The three-screen workflow runs on recorded Delta India candles. AlphaTrend BTC
is seeded through the normal paper ledger, and an ETH strategy can be compared,
subscribed, and run before the shock. The Report shows portfolio risk, a
reduction proposal, and the resulting audit entry. Seven Marketplace strategies
were backtested on the same full interval. TradingView intake is an optional
authenticated paper endpoint and custom bot fit is based on saved backtests.

For books of up to eight algorithms, the portfolio headline measures effective
bets using returns observed at the same time across the book, with at least
30 shared hourly observations. The three-screen UI also shows each algorithm's
profit or loss since midnight UTC when it has an opening mark.

Run `sh scripts/local_guardian_demo.sh` for the local fallback. Run
`uv run python scripts/verify_guardian_demo.py` to reproduce the recorded flow
on a disposable account, including the kill switch and duplicate approval.

The initial demo account starts AlphaTrend BTC so that additions can be reviewed
from an actual one-strategy baseline. Custom fit uses saved backtests. Editing
rules does not calculate a live fit, and the starter account has no seeded
TradingView bot. Public Render still serves the earlier build. The recorded
workflow and its screenshot walkthrough were verified locally.

Use the actual ETH and BTC Mean Reversion verdicts in the deck and show the
two-day estimate change as a reduction in projected risk. All seven recorded
backtests lost money during the shared period. The replay demonstrates
position size and overlap, with no claim about realised savings.

## Live workspace preview

The opt-in live profile synchronizes BTC, ETH, SOL and XRP finalized Delta
India candles. Dashboard charts, BTC/ETH paper execution, strategy reporting
and Guardian consume the same committed market clock. The public feed smoke
test reconciled 36 synchronized intervals through 22:35 IST on 12 Dec 2026.
The existing Render service stays on the recorded demo profile.

### Interactive market experience

Set GUARDIAN_MARKET_EXPERIENCE=true to open the four-asset market, strategy shelf, visual rule builder and Guardian workspace. Give this profile its own GUARDIAN_DB_PATH, GUARDIAN_MARKET_DB_PATH and GUARDIAN_HISTORICAL_PAPER_DB_PATH. Run the API with one worker for one playback clock. The bundled Delta recording runs offline. The UI offers global pause, resume, 1×, 5× and 10× playback. Capital reservations and approved reductions validate the reviewed portfolio and reconcile simulated fills on the shared ledger.

### Guardian risk workspace

Overview, Strategy Intelligence, Stress & Scenarios and Advanced Analytics now share the current paper ledger. Strategy activation uses Guardian's conditional entry preview. Approved trim and close actions are reconciled through the paper execution engine. See [Guardian risk workspace](GUARDIAN_WORKSPACE.md) for the data-source audit, calculation assumptions and repeatable demo.

## Guardian V3 · 13 December 2026

Local checkpoint. Insights and Pro use the paper ledger for signed exposure flow, same-shock comparisons, feasible interventions and measured fill receipts. The browser walkthrough confirmed two reductions and verified the post-fill book. See [Guardian workspace](GUARDIAN_WORKSPACE.md) for calculations, replay observations and scope.

## V6 market providers and scenario playback

The local V5.1 rehearsal still runs on private Delta recordings. The current
source tree and Render build context exclude those recordings. Public mode
uses the deterministic synthetic provider unless a cleared scenario manifest
is supplied. Delta distribution requires explicit authorization. The existing
branch history contains recordings and is unsuitable for public publication.

The scenario library supports isolated historical playback and a window-by-window
comparison of BTC Channel Breakout and BTC Mean Reversion. The one-strategy
ON/OFF experiment logs approved simulated trims and confirmed next-open fills
in a separate experiment journal. See [V6 market providers](V6_MARKET_PROVIDERS.md).

V6.1 adds the segmented environment selector, recorded and synthetic galleries,
blind replay presentation, full and conditional regime correlations, and
a two-strategy approval-gated trim experiment. See
[V6 market providers](V6_MARKET_PROVIDERS.md) for measured results and limitations.

## Guardian V6.2 · 14 December 2026

The Markets landing page opens on the session chart. Its compact environment control exposes source and simulation time. Marketplace, rule history, strategy equity, the order ticket, Insights, Pro and Market Lab use the shared visual system. Scenario navigation preserves the selected replay cursor across Replay, Strategies, Guardian and Compare Results. A blind, unstarted run cannot reveal the cross-scenario comparison.

Browser review used isolated synthetic sessions, including two and three concurrently invested strategies, confirmed paper reductions, and both decisions of a retrospective experiment. A new endpoint regression catches the V6.1 paired experiment bug where the ON path ran only the first strategy. New paired receipts are independently keyed. Existing receipts remain available as historical evidence and should not be used to validate paired results. The risk and simulation packages were untouched.

The two-strategy rising-market example ended at $10,207.58 with the approved simulated reductions and $10,405.20 without. Both began at $10,000. The package contains desktop and mobile captures, including the two receipts of 16 contracts each. Isolated scenarios expose contract exposure and aggregate equity. They do not supply portfolio expected shortfall or per-strategy mark-to-market P&L at every cursor.

Short desktop playback samples observed zero layout shift on Markets. On Insights, anchoring the exposure ring and asset rows eliminated reflow as strategies opened or closed. Final sequential five-second samples reported layout-shift sums of 0 at 1× and approximately 0.0000095 at both 5× and 10×. These samples do not establish a performance bound for other devices or sessions.

## V7 implementation checkpoint

See [V7 readiness](V7_READINESS.md) for evidence against the six official requirements and [the submission README draft](V7_SUBMISSION_README.md) for setup and the core paper journey. Decision Explorer evaluates the replay ledger and optional sandbox exposure without writing to either ledger. Connected Demo verifies signed read access on the fixed India testnet origin. Successful real-account verification, exchange-backed order lifecycle and the hosted judging journey are open.

## V7.1 Connected Demo implementation

The private India testnet order path signs account, market and order requests as appropriate, requires an explicit approval after Guardian review, and persists exchange state separately from the replay account. Decision Explorer now visualizes requested versus eligible size, expected shortfall and risk-budget usage. See [setup, verification and limits](V7_1_CONNECTED_DEMO.md). Account-authenticated verification and organizer confirmation are pending.

## V7.2 authorized judge configuration

The organizer clarification and deployment settings are in [V7.2 judge release](V7_2_JUDGE_RELEASE.md). The authorized configuration opens the live workspace, starts the public feed server-side, and loads recorded scenarios from private host files. The production-paper Decision Explorer uses the live ledger. The separate private India testnet pipeline adds quantity and submission rate caps. Dedicated credentials are pending.
