# Open engineering issues

These frozen risk items were verified during Phase 0 and carried forward with no formula changes in Phase 1. They require a dedicated risk-validation milestone.

| ID | Evidence and consequence | Suspected cause and required validation |
| --- | --- | --- |
| RISK-01 | The seed-42 simulated demo first enters RED at 2026-01-30 06:00 UTC, 78 hours after the January 27 00:00 peak-loss close. The demo is evidence of late escalation. | The ladder measures the current portfolio against a fixed capacity using model scenarios and does not forecast a loss event. Isolate regime inputs, scenario construction, mark state and hysteresis with as-of fixtures. Predefine warning metrics and evaluate on multiple holdout stress paths and observed data before claiming warning lead time. |
| RISK-02 | An independent sample of 40 losses of −$1 yields floored ES95 $0 and a bootstrap interval of [−$1, −$1]. This interval is for a different estimand from the point on the report. | The point floors the tail mean at zero. The bootstrap retains signed resampled tail means. Pin an all-gain and a mixed-sign pre-change fixture, compare intervals for the raw versus floored estimator, and validate confidence and UI consumers before choosing a scoped change. |
