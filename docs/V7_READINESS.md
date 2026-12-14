# Guardian V7 readiness

The official Prototype Guidelines, pp. 1–5, specify six must-haves and three submission items. The five-page PDF is the source for the judging requirements. The V7 implementation brief also requests a separate India testnet environment and verified execution lifecycle. Real-money execution is outside Guardian's scope.

| Official requirement | Current evidence | Remaining verification |
|---|---|---|
| Runs on Delta's real APIs | Existing public candle, quote and recovery provider. Connected Demo sends HMAC-signed read requests to the fixed Delta India testnet host. Tests verify signing, limited response fields and the public deployment gate. | Authenticate with the team's own testnet credentials. Verify live connectivity from the judge environment and obtain organizer confirmation for display and distribution. |
| One complete user journey | The V5.1 endpoint regression activates Marketplace and custom strategies, detects shared exposure, prices a reduction, confirms simulated fills and reconciles the risk and audit. | Demonstrate the journey on the judge link. Connected Demo currently verifies reads. Exchange-backed submission, cancellation, partial-fill handling and reconciliation are outstanding. |
| Real AI or decision logic | Expected shortfall and shared risk scenarios use the existing engine. Decision Explorer checks expected shortfall plus modeled execution cost and gross asset concentration. Tests cover allow, resize, block and kill switch. | The Explorer is advisory and does not gate all automatic strategy orders. Routing and independent execution validation are outstanding. |
| Interactive web page | Decision Explorer changes instrument, whole-contract quantity, signed extra sandbox exposure, loss limit, concentration limit and directional shock. Existing Markets, Portfolio and Guardian charts use evaluated data. | Hands-on acceptance on the judge link. |
| Clear case for Delta | This report includes measured paper results and an illustrative commercial model. | Validate inputs with Delta before using the model in a business forecast. |
| Code and backup | The repository contains setup instructions, regression tests and reproducible replay. The V6.2 visual walkthrough records the core flows. | Provide and verify the public code URL. Publish only a clean snapshot with permitted assets. |

## Submission and demo

1. Hosted judge link. Pending organizer agreement and verification.
2. Clean repository link. Pending publication.
3. Short README draft. See [Submission README](V7_SUBMISSION_README.md).

| Time | Show |
|---|---|
| 0:00–0:45 | Explain how different algorithms can share the same underlying exposure. |
| 0:45–1:30 | Show the Delta market source and Connected Demo read verification. State the execution environment explicitly. |
| 1:30–2:30 | Activate one Marketplace strategy and one custom bot and observe their exposure. |
| 2:30–4:15 | Show the overlap, then invite a judge to vary order size, risk limit or shock in Decision Explorer. |
| 4:15–5:45 | Review the proposed trim, confirm a paper reduction, then match confirmed fills to the updated risk and audit. Use exchange-backed execution only once integrated and verified. |
| 5:45–7:00 | Show prototype numbers, the trade-off and the business scenario. |

Label any replay fallback to the judges. An approved replay reduction is distinct from a connected testnet order and from a retrospective ON/OFF experiment.

## Measured results and commercial hypothesis

The private recorded V5.1 rehearsal reproduced $4,964.92 gross exposure and $363.17 estimated shortfall at 95%. A 50% paper trim produced two simulated fills. Projected shortfall was $181.59 and the next marked portfolio recalculated to $180.99 with $2,474.38 remaining gross exposure. Simulated fees and slippage totaled about $1.74.

In a separate synthetic rising market, two strategies started with $10,000 total. The reduced portfolio finished at $10,207.58, versus $10,405.20 without intervention. The approved trims reduced participation in the subsequent rise.

Making hidden portfolio overlap visible can help users evaluate a second Marketplace algo or custom bot with more confidence. Test the effect on first activation, repeat use, retained trading accounts and executed volume in a pilot. Illustrative inputs only: 1,000 eligible accounts, 2 percentage points higher monthly retention, $5,000 eligible monthly volume per retained account, and a 0.04% effective fee rate imply 20 additional retained accounts, $100,000 additional monthly volume and $40 monthly gross fees before rebates, costs and reduced trading elsewhere. These inputs are neither Delta customer figures nor observed product impact. Reducing exposure can lower trading volume and foregone upside can affect adoption.

## Model and operator boundaries

Decision Explorer uses the current replay snapshot plus an optional signed position in the selected linear perpetual. Positive extra contracts increase long exposure and negative contracts add short exposure. The hypothetical shock moves all assets together. Tail loss and modeled costs drive the loss limit. Gross notional per asset drives concentration. If the full request breaches a limit, the explorer tests 75%, 50% and 25% in descending order, rounded to the lot size. A block can mean the three sizes tested did not qualify. The explorer makes no submissions and adds no ledger entries.

Use demo credentials only on the private server with `GUARDIAN_MODE=testnet`. The public deployment flag disables authenticated reads even when credentials exist. A green read status shows only the routes Delta acknowledged and does not infer order permissions. Account data stays on the server.

Organizer clarification to request covers approved testnet host and products, access-controlled displaying of live observations, history caching, screenshots and recordings, and the judge-accessible link. No clarification has been sent or received through this repository.
