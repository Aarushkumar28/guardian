# P4 frontend assumptions

P3 API/risk/sim remain frozen. No financial calculation is implemented by the UI;
it only formats returned USD/fractions, selects/filter tables and maps observed
points onto a chart. Test-only fixtures are explicitly mocked and not used by the
application. There are no production demo figures.

- /api is a same-origin prefix. Vite rewrites to the existing loopback API and
  forwards WebSockets. No service credential or Gate secret enters the browser.
- Every successful HTTP payload must say simulated:true. The API's field shapes
  are hand-written in one client from docs/api.md and verified against real reads.
  This is not a runtime validator for every field of an arbitrary remote server.
- Health retries each second until warm. Active desk reads are invalidated on
  events/mutations; expensive current-tick preview/budget require pause, and full
  collision history is scoped by run id, with explicit refresh. No mutation retry.
- Persisted stream events deduplicate by seq. Ping repeats cursor, not a tick.
  A refused cursor/backlog clears observed history and warns before fresh resume.
  The chart is session-local and only links adjacent observed ticks. A seek can
  replace a recorded point; a new run clears old run data.
- API lacks total tick count. Slider covers observed ticks; exact input relies on
  server validation. Preset lengths are not duplicated as frontend constants.
- Config constants include the registered API choices/limits and declared$50k
  candidate allocation; none is a simulated result. Numeric-literal guard covers
  screens/shared UI; formatting precision, endpoint paths and CSS are not financial
  data. The guard is a regression aid, not a proof against every possible string.
- D always carries model limitation. E costs are unavailable via this API, so no
  premium/theta figure is copied from a static report. No false hedge promise.
- Structural results use the API's peak-exposure as_of and source history counts,
  not the replay cursor. Candidate structural pairs have no observed-day counts.
  Low-confidence empirical pairs have no headline/highlight eligibility.
- Auto cannot be enabled from the UI because the API exposes no server allow_auto.
  Suggest/off settings and explicit approvals remain available. Server is the
  authority for every mutation and kill guard; user notes/reasons are sent normally.
- Confirmation uses native modal dialog/focus restoration, Escape cancellation,
  busy disabling and no optimistic fills. State is reconciled from the response.
  Repeated completed results say already executed; stale409s explain server codes.
- after_action remains what-if; RED can persist after a reduction. No attempt is
  made to infer a second action, feed overlays into tape or change the solver.
- Gate has no tester route. No browser signing and no embedded financial fixture
  masquerades as live output. Compare has no series; honest empty state only.
- Semantic axe checks run in jsdom without contrast/layout; direct browser
  controls were checked at1280/390px. Footer/text contrast was reviewed via explicit
  CSS values, not claimed as an exhaustive WCAG audit. Tables scroll horizontally
  inside their panels rather than squeezing evidence into illegible cells.
- User preferred direct browser access over further screenshots; remaining
  walkthrough is a text record of observed UI interactions, not a video artifact.
- Scope apps/web means the phase record and assumptions live here; historical
  root docs remain unchanged. CI automatically runs web tests through npm run lint
  called by existing make check. No API/infra/Makefile changes needed.


## P4 review clarification

All candidate deltas use neutral presentation; ordering is by modelled change,
not a recommendation. D estimates are unreliable either way under the static
engine; E lacks full cost data and says so next to its figure. No backend data
has changed. Stale status covers all live figures, with actual receipt UTC distinct
from simulated market as_of. Queries must refresh after resumed data before the
stale state clears. A run change in hello drops old history. Claims and offline
asset guards are regression checks, not universal language/security proofs.
Production console had no errors/warnings after the icon fix;2 verbose timing
notices remain. Palette contrast measured, no full WCAG audit. Future Compare
policy variants must be resolved and pre-registered before any new measurement.
