# P4 direct browser walkthrough — SIMULATED

Executed in the user's Chrome at http://127.0.0.1:5173 on 2026-12-11.
Backend: frozen P3, seed42, K3000 per source / 6007 scenarios. Dedicated local
SQLite /tmp/guardian-p4/desk.db, option lot assumption .001. No real orders,
credentials or exchange connection. Numbers below were read from live browser
accessibility state; none is used as a frontend fixture or demo constant.

1. Opened app. Health warm readiness completed. Overview showed ES95 $1599.71,
   CI $1553.66–$1672.17, valid coverage, 6007 scenarios and MANUAL suggest-only.
2. Browser found stream Connecting while HTTP worked. Added Vite ws:true proxy;
   reload showed Connected. No API changes.
3. Used exact-tick form to seek96, Play at1 tick/s. Observed firstRED at100,
   Jan30 06UTC, ES95 $4331.69. Paused around105 and sought100 for review.
   Chart recorded actual observed ticks; no line is drawn across missing ticks.
4. Inbox showed scale/pause proposals and non-executable MANUAL review at100.
   Clicked Approve A scale; dialog stated simulated reduce-only, never touches
   exchange. Confirmed. UI showed executed, separate after_action $4331.69 ->
   $3624.68, RED, A122.0%, B113.1%, MANUAL104.7%; further actions may be needed.
   Orders: two A option buys .176 each, exposure .5 -> .324, reconciled,
   reduce-only, model marks $6205.38 and $5772.65. Frozen tape unchanged.
5. Preview at100: E -$3748.94 (ES582.75); D -$1746.44 (ES2585.26) with explicit
   model limitation, not a hedge claim; C +$3287.86 (ES7619.55). Selected each.
   Cost information unavailable is stated instead of invented. Dated shock table
   showed API loss_without/loss_with values and negative-loss-as-gain label.
6. Demo empirical collision: every pair Low confidence, no eligible headline;
   actual day n and seeded intervals displayed. Structural toggle labels
   observed days/CI N/A and exposes source history counts/as-of.
7. Budget selector used2x default without modifying replay; usage shown in USD,
   lead-time table and explicit not-a-prediction wording. Demo RED is78h late.
8. Audit Verify chain returned valid24 rows at that check. Further controls append
   rows, so this count is intentionally a point-in-time observation.
9. Settings: suggest; auto disabled because server authorization is not exposed.
   Entered reason P4 simulated walkthrough; Enable kill -> confirmation ->
   confirmed. Header/banner switched ON; no Gate/browser signing path exists.
10. Compare showed only offline comparison unavailable, no fake performance chart.
11. Selected long_run and Reset through the UI. Waited for frozen API load/readiness.
    New run id; old orders/proposals absent from current-run lists; kill remainedON.
12. Long empirical A/C featured only when eligible: calm .996, stress .967,
    intervals [.985,.999] / [.942,.984], jump-.029 interval[-.054,-.008],
    n54/35/60 days. B pairs remained Low confidence and unhighlighted.
13. Structural source history32 calm/25 normal/8 stress, peakJan11 00UTC,
    observed n/interval N/A. Structural A/B stress .080 was not inflated.
14. Chrome responsive toolbar explicitly set1280 then390px. At390, directly
    navigated Overview, Collision, Preview, Budget, Inbox, Audit, Settings,
    Compare; labels/tables/forms remained accessible. Tables scroll within their
    containers; candidate/metric/form grids use the mobile single-column layout.
    No mobile screenshots were taken following the user's preference.
15. At390 opened Disable kill confirmation, pressed Escape. Dialog closed,
    kill remainedON. Component regression checks cancellation and no API mutation.

This is a text event record of direct browser verification, not a video recording.
Automated axe checks cover semantic rules for every screen in jsdom; color contrast
is not evaluated there because jsdom lacks layout. Native browser checks cover
live controls and responsive access. No complete browser contrast audit is claimed.
