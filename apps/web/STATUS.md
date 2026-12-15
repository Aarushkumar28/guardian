# Guardian P4 checkpoint

2026-12-11. **P4 reviewed and accepted by Claude** in the existing browser chat.
Final disposition at10:36: no remaining frontend-only blocker. Review fixes and
checks are recorded below. Local tag `p4-complete` records the reviewed checkpoint. Stopped at reviewed P4; no integration/API/Compare phase started.

Scope was strictly apps/web. API, risk and sim are byte-unchanged from
p3-complete (`58ec101`). No market/strategy parameter or risk formula changed.
Historical root docs/STATUS.md remains the P3 record; this status stays inside the
approved P4 scope.

## Implemented

- Shared typed API client that refuses unlabelled data, no mutation retries;
  structured error explanations and aborted obsolete reads.
- Health readiness polling; replay play/pause, speed, observed-tick slider,
  exact seek, preset/reset/run id. Persisted WS cursor, reconnect/dedup, keepalive
  handling, bounded invalidation. Cursor/backlog refusal resets the chart with an
  explicit history-unavailable notice. No interpolated lines across missing ticks.
- Overview: computed ES/CI/confidence/coverage/warnings, usage/position table,
  MANUAL suggest-only, observed history with ladder markers.
- Collision: empirical/structural labels, counts/CIs, eligible A/C example only,
  low-confidence badges and no low-confidence highlights; structural source counts.
- Preview: actual ranked C/D/E, dollars first, percent suppression, model flag D,
  dated shocks. Declared allocation disabled. E costs explicitly unavailable.
- Inbox: confirmed simulated reduce-only approval, reject/dismiss, structured facts,
  409 messages, executed status, reconciled orders, after_action and still-RED note.
- Budget: fixed sensitivity multipliers and episode lead times; no prediction claim.
- Audit: filter and chain verification. Settings: enforcement/preauth, confirmed
  kill/reason and persistent banner, honest Gate unavailability. Compare: empty.
- Persistent SIMULATED and disclaimer; semantic tables/forms/dialog; focus outlines,
  reduced-motion CSS and mobile grids. Direct live browser checks at1280/390px.

## Tests / build

Initial P4 full `UV_CACHE_DIR=/tmp/guardian-uv-cache make check`: **passed**.
Python249 passed,2 opt-in skips, one existing Starlette warning,104.82s.
Frontend43 tests in5 files passed,2.22s; ESLint, strict TypeScript, Vite passed.
JS303.43kB /93.13kB gzip; CSS19.55kB /5.50kB gzip; build579ms.
`npm audit`:0 vulnerabilities. No production dependency added.

Tests first caught the missing screen behavior, WS stale/rejected backlog cursor
and Escape focus fallback. Test coverage includes structured client errors/no
unlabelled data/no automatic mutation retry, reconnect/dedup/recovery/cleanup,
loading/error/empty states, low confidence, near-small-base percent suppression,
manual review protection, confirmation,409 messages, kill and offline Compare.
A syntax-tree numeric-literal guard covers screens and shared UI; its own fixture
proves an embedded numeric result is rejected. Explicit config lives in constants.
Eight axe checks have0 semantic violations. jsdom lacks layout/color-contrast;
no complete browser contrast or visual regression audit is claimed.

## Measured live browser walkthrough — SIMULATED

See [the direct browser record](checkpoint/BROWSER_WALKTHROUGH.md) and
[read-only API evidence](checkpoint/live-evidence.json). These are checkpoint
records; the application never imports them as live figures.

- Played from96 across firstRED100, then paused/sought100. ES95$4331.69.
- Approved A reduction via confirmation; two reconciled option fills .176 each,
  exposure .5 -> .324. after_action ES$3624.68, stillRED, A122.0%.
- Selected C/D/E at100 from real responses. C+$3287.86; D-$1746.44 with model
  limitation; E-$3748.94. These differ from the peak/spike results because the tick
  differs. No values were tuned or hardcoded.
- Long_run empirical A/C .996 calm/.967 stress, n54/35/60 days and intervals.
  Demo all pairs low-confidence; B remains low-confidence on long_run.
- Audit verified24 rows at one check, then kill ON with explicit reason;
  subsequent actions append audit rows. Kill survived preset reset.
- All8 screens directly navigated in390px emulation; Escape canceled mobile kill
  change, no API mutation. User requested direct browser controls instead of more
  screenshots; no mobile screenshot set/video claim. Earlier desktop captures
  remain temporary only and are not committed.

## Deliberate contract limits

API is frozen. E premium/theta, server allow_auto, total replay length, Gate tester
and Compare series are not exposed. UI says unavailable or uses a safe supported
control: fixed declared allocation, auto option disabled, observed-only slider plus
server-validated exact seek, no Gate signing/tester, no Compare chart. Gate is
advisory and never forwards. No new API routes or model calculations were added.

The root deployment/infra uses its existing web proxy configuration; the direct
browser walkthrough used the Vite loopback /api proxy with WebSocket forwarding.
Deployment end-to-end verification is P7, outside this phase. Local servers were
left running for review: frontend127.0.0.1:5173, frozenAPI127.0.0.1:8000, dedicated
simulated DB /tmp/guardian-p4/desk.db. During the initial walkthrough long_run was paused with kill ON. The reviewed
production walkthrough cleared kill through confirmation, replayed and paused at100;
these are observations, not a promise about subsequent user-controlled state.

## Reviewed fix pass

[Review and disposition](checkpoint/P4_REVIEW.md): neutral candidate estimates,
D/E caveats beside figures, stale receipt timestamp/reconnect run reset, claims
wording guard, offline emitted-asset guard and local favicon404 fix. Palette
contrast measured; no full WCAG audit. Production console: no errors or warnings,
with2 verbose performance notices disclosed. API/risk/sim remain byte-unchanged.

Final `UV_CACHE_DIR=/tmp/guardian-uv-cache make check`: **passed**.
Python249 passed,2 opt-in skips, one existing Starlette warning in109.11s.
Frontend60 tests in8 files passed in2.61s; Ruff, mypy, ESLint, TypeScript,
production build and external-origin guard passed. JS304.70kB /93.50kB gzip;
CSS19.80kB /5.58kB gzip; build561ms. No review dependency added.
[Final check transcript](checkpoint/reviewed-make-check.txt). Initial measurements
above are historical. Frozen-path diff and `git diff --check` are empty.

## Commits and review handoff

- 7f0f51e — typed client, resumable stream, test tooling.
- 2fb5510 — screens, safety/error states, component/accessibility/numeric tests.
- 05f3c65 — initial P4 checkpoint docs.
- c0041cb — neutral candidate estimates, freshness/run recovery and review tests.
- 6811f9e — offline build guard and local favicon.
- Reviewed docs/evidence are committed at the p4-complete tag.

The [historical review draft](checkpoint/REVIEW_TO_CLAUDE.md) is retained; it was
subsequently posted and reviewed. [Final review](checkpoint/P4_REVIEW.md) records
acceptance and open integration tasks. p4-complete is a frontend checkpoint;
Docker/nginx, E costs, Compare and the Gate terminal script remain unstarted.
