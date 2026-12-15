# Guardian V7.2 judge release

## Organizer clarification

The team supplied the following organizer response in the V7.2 implementation brief.

> Real money is not required. What we need is a working backend on Delta's real APIs with your own API key, running on live market data & the app must actually show it can place, resize, hedge or block orders. Every action has to be real code, not a scripted screen.
>
> Yes, you can show live Delta market data and your recorded historical data on your hosted prototype and in your demo recording. We need a live web app link they can open and use straight away, plus your code repository with a short README.

This authorization covers the hosted hackathon prototype and demonstration recording. Repository redistribution and unrelated commercial use are outside the authorization supplied here. The organizers did not specifically name India testnet. Guardian uses India testnet for exchange-backed demo orders and live Delta India production observations for the paper workspace. The two clocks, ledgers and order endpoints are separate.

## Public Render service

Use the existing `guardian-paper-v2` service and the clean `codex/judge-v72` source branch in the Guardian repository. The Render blueprint declares the public configuration. For an existing standalone Render service, set the same environment values in its settings and deploy the chosen commit. The public service has no authenticated order or account routes, even if credentials are accidentally added. Keep exchange credentials out of this service.

| Variable | Value |
|---|---|
| `GUARDIAN_PUBLIC_DEPLOYMENT` | `true` |
| `GUARDIAN_DELTA_DISTRIBUTION_AUTHORIZED` | `true` |
| `GUARDIAN_MARKET_EXPERIENCE` | `true` |
| `GUARDIAN_LIVE_WORKSPACE` | `true` |
| `GUARDIAN_LIVE_MARKET_DEFAULT` | `true` |
| `GUARDIAN_MODE` | `replay`, for the legacy paper API clock |
| `DELTA_DEMO_ORDERS` | `false` |

Provision the team's two verified recording files on the approved host. Render can store the gzip file as text in the `delta-5m.json.gz.b64` secret file and store `delta-event-days.json` as the second secret file. The Docker entrypoint decodes the gzip into a private temporary directory only when distribution is authorized and both secret files exist. On a different host, mount both original files in one private directory and set `GUARDIAN_RECORDINGS_DIR`. Keep both files out of Git, public build contexts, and URLs. The sample testnet execution configuration remains in [Connected Demo](V7_1_CONNECTED_DEMO.md).

The public service uses a shared disposable paper account. Its free deployment can cold-start or lose paper positions on restart. The authenticated demo needs a separate privately gated service or presenter-controlled machine, persistent order-journal storage, and eligible host egress if Delta requires IP allowlisting. Testnet policy bounds each order and the resulting position to 100 contracts by default and permits up to three submission attempts per rolling minute per dedicated key. Public and private demo data must stay separate.

## Judge walkthrough

1. Open the live homepage. Watch the last-trade timestamps and forming candle update. BTC and ETH support paper orders. SOL and XRP are watch-only.
2. Activate a Marketplace strategy and publish a custom bot in the live workspace. Observe positions on the shared live paper clock. Strategies evaluate at finalized five-minute boundaries.
3. Open Guardian → Decision Explorer. Change a proposed order and the modeled limit. Inspect requested and eligible size, expected shortfall and budget use. This view reads the selected production-paper portfolio and leaves it untouched.
4. Open the private Connected Demo, verify signed account reads, and review a marketplace or published custom signal against testnet positions. Approve an eligible order, reconcile the exchange order and position, and inspect recalculated modeled risk. A blocked quote cannot pass the approval endpoint.
5. Return to Market Lab. Replay a recorded scenario and compare Guardian ON and OFF. Keep the captured output labeled as a modeled paper experiment.

The V7.1 order pipeline uses operator-triggered Marketplace and immutable custom rules on finalized testnet candles. Continuous automated submissions, exchange-backed hedge products and per-judge public accounts are outside this implementation. The public judge flow is interactive without account credentials. Authentic testnet order evidence depends on dedicated credentials and private ingress.
