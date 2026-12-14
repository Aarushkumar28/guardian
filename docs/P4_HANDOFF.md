# Future P4 handoff — not started

Claude accepted P3 in the existing project chat on 2026-12-11, then supplied the
following next-phase brief. User direction is still required to start P4. The
browser now displays its free-message limit, resetting at 10:20 AM as shown by
Claude; no upgrade or account change was made.

Scope: apps/web only; API/risk/sim frozen. Order: Overview, Collision, Preview,
Inbox, Budget, Audit, Settings, Compare. One shared typed API client based on
api.md. Every financial figure from API; no hardcoded demo figures. Persistent
SIMULATED badge, not-financial-advice footer, loading/empty/error states, keyboard
accessibility and visible focus, 390px and 1280px layouts.

- Shell: poll /health every second until warm:true; replay play/pause/speed/seek/
  reset and run id; kill indicator. WS reconnect after_seq and deduplicate persisted
  events. JSON pings repeat seq and must not be mistaken for a new data event.
- Overview: computed ES95, CI/confidence, coverage/warnings; strategy usage/budget,
  level, positions/notional; MANUAL suggest-only; streamed ES history with ladder
  changes. Label contribution units USD.
- Collision: structural/empirical toggle, both rhos/CIs/jump, n in days, source
  counts for structural, confidence badges; low-confidence pairs cannot be
  headline/heatmap highlights. A/C featured with actual API values.
- Preview: ranked C/D/E, dollars first and suppressed percent respected; D model
  limitation; E cost if supplied; dated shock table; allocation disabled at the
  declared $50k value until API explicitly supports alternatives.
- Inbox: proposal status/explanation/source/facts; approve/reject with note;
  simulated reduce-only confirmation; orders/reconciliation and after_action.
  RED after action means risk reduced and further action may be needed. Handle
  kill/invalid-state/already-executed responses; manual review is not executable.
- Budget: registered multiplier selector and API lead times, no prediction claim.
  Audit: filters and chain verification. Settings: enforcement/preauth/kill.
  Gate is advisory, no order sent; never put a signing secret in the browser.
- Compare: honest empty state; no API series exists yet. Do not draw fake charts.
  P6 has the pre-registered offline comparison rule in STATUS.md.
- Tests: mocked states per screen, reconnect/dedup, low-confidence and percent
  suppression, 409 handling, confirmation and numeric-literal guard with explicit
  constants/tests exceptions; accessibility checks; make check, bundle size,
  screenshots at both widths and a live-API demo walkthrough.

Resolve these contract gaps honestly before implementing dependent UI:

1. P3 preview currently does not expose E premium/theta. Display unavailable or
   request an explicitly scoped API addition; never insert report figures by hand.
2. GET settings does not expose server allow_auto. A request can return
   auto_not_authorized; do not assume client knowledge of the env flag.
3. No server-side Gate tester route exists. No browser signing. Captured outcomes
   are computed records in p3-checkpoint.json, not a live API tester. If using them
   later requires serving the recorded JSON, approve that integration explicitly.
   Tick-zero pass/scale/veto are under gate; final_review_proof contains RED/kill
   at tick100. Use the actual evaluated tick on each record, not Claude's proposed
   blanket “recorded at tick0” wording.
4. P3 currently returns invalid_state on reject after executed; use the returned
   code rather than assuming an already_executed code exists.
5. Frontend guard rules must allow ordinary layout/config constants and never
   conflate them with invented financial data.

P7 integration list: make demo prints ready only after /health warm:true; wire
opt-in canonical 880-tick tests into nightly/release CI. Those changes were outside
P3 allowed paths and have not been made.
