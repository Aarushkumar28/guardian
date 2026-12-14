# Reviewed P4 checkpoint — SIMULATED

2026-12-11. Direct review resumed in the existing Claude browser conversation:
https://claude.ai/chat/185d7afe-0feb-44f8-b4a1-d0d397edd20d

The queued checkpoint had been posted at10:21 after the earlier usage limit.
Claude accepted it at10:22 and requested neutral D styling. Codex explicitly
reconfirmed the user scope: frontend fixes only, API/risk/sim frozen, stop atP4.
Claude added bounded frontend checks at10:23. After measured evidence was returned,
Claude's10:36 response was **“Final P4 disposition: accepted. There is no remaining
frontend-only blocker.”** The tag is conditional on the final make check passing.

## Findings and disposition

- Candidate values were green/red according to sign. All candidate deltas and
  selected cards now use neutral styling; signed dollars and API ordering are
  preserved. Copy says sorted by modelled change, not a recommendation.
- D row and detail state that static scenarios cannot represent trend-following
  convexity and the estimate is unreliable in either direction. Negative and
  positive D deltas are tested; no candidate row has benefit/harm classes.
- E's rank row states premium/theta unavailable and not the full cost, adjacent
  to its figure. No API pass-through or invented cost was added under the freeze.
- Live figures now have a stale-data status with last verified receipt UTC,
  initially stale and stale on disconnect/refused cursor. Freshness clears only
  after a resumed event plus active query refresh. The simulated market timestamp
  remains separate from delivery time. Reconnect hello with a different run id
  drops local history. Tests cover both directions and expired/backlog recovery.
- Claims guard scans production UI string/JSX nodes and rejects registered banned
  claims. Its only exact reasoned exception is the required D-not-a-hedge warning.
- Build guard checks emitted HTML/CSS/JS/SVG for external resource/network origins.
  Relative local resources pass; DOM namespace and React diagnostic identifiers
  are distinguished from requests, as are inert license comments. Tests prove
  remote assets and direct requests (even to a diagnostic origin) fail. This is
  a static regression guard, not a general-purpose security proof.
- Direct production Chrome console inspection found favicon.ico404. A failing
  asset test preceded the local SVG icon fix. Rebuild/reload removed that error.
  All8 screens were navigated on the built frontend at127.0.0.1:5174; long_run
  A/C evidence, C/D/E copy, budget, Inbox, audit, Settings and empty Compare read
  from the frozen API. Playback96 crossedRED100; paused/returned100 and approved A
  after confirmation. Two simulated reconciled reductions .176 each, .5 -> .324,
  and after_action$4331.69 -> $3624.68RED,A122.0% were observed again.
- Console sidebar explicitly reported **No errors / No warnings** after that
  normal walkthrough. It also had2 verbose performance messages: click195ms and
  forced reflow140ms. They are recorded, not described as zero total messages.
  No screenshot or backup video is claimed in this review pass.
- Ladder/confidence/kill status is textual, not color alone. Kill and stale status
  use live regions. Palette contrast measured: green9.49:1,amber9.65:1,red8.74:1,
  kill9.86:1,neutral candidate12.79:1. CSS-presence/contrast regressions guard these
  pairs. **Palette contrast measured; no full WCAG audit.** jsdom axe semantic
  checks do not evaluate layout/contrast. Browser text and styles were inspected
  directly; no exhaustive per-element contrast assessment is claimed.

## Frozen scope

No changes to apps/api, packages/risk or packages/sim relative to p3-complete.
No model defaults, formulas, trading parameters, scenarios or figures were tuned.
Only apps/web source/tests/build guard/local assets and checkpoint docs changed.
No new dependency in the review pass. No real exchange order or forwarding path.

## Not demo-ready: explicit follow-ups

These were requested by Claude but are outside this user-requested frozen P4 pass:

1. Reopen integration scope for make demo/Docker/nginx HTTP+WebSocket verification
   and a ready banner. Vite production preview is not the Docker deployment.
2. Reopen API scope for read-only E premium/theta pass-through, then display it.
3. Separately approve/register Compare policy, offline computation, endpoint and UI.
   Claude's later closed-loop/next-tick-latency proposal differs from the older
   trigger-scale rule; resolve/register before measuring, not during this phase.
4. Gate terminal script using an env secret and advisory/no-order wording.
5. README/architecture/claims register/demo script, backup recording, clean-clone
   check, rehearsal and eventual demo freeze. No v1.0-demo claim or tag here.

Demo script must explicitly switch to long_run for eligible A/C; demo preset is
all-low-confidence. Kill persists across reset, so an authorized “unkill” belongs
on the rehearsal checklist. Do not claim D as a hedge or that a reduction clears
RED. P4 acceptance is frontend acceptance only.
