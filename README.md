# Guardian

Guardian shows retail algo traders how risk changes when their strategies trade the same assets. The desk compares the portfolio before and after an order, explains Allow, Resize, or Block, and reconciles eligible, operator-approved orders in Delta India's testnet. **Production real-money execution is disabled.** Guardian is a prototype, and its model estimates are not financial advice.

## Use the desk

1. Open Markets. BTC and ETH are paper-tradable, and SOL and XRP are watch-only. Prices use Delta India public WebSocket data. Strategy evaluation uses finalized five-minute candles.
2. Activate a Marketplace strategy or publish a custom bot. Open My Strategies for portfolio accounting and Guardian for overlapping exposures and risk.
3. Open Decision Explorer and vary the order size or modeled loss limit. Open Market Lab for recorded and synthetic scenarios and Guardian ON/OFF comparisons.
4. For an authorized testnet rehearsal, open the presenter-only Connected Demo. Review a fresh quote, approve one exact order, then reconcile the exchange result and positions. Leave writes off outside the rehearsal.

## Architecture

React and Vite serve the UI. FastAPI serves the app and same-origin API. Separate ledgers store the production-market paper workspace, historical replay, and private India testnet orders. Raw recordings are mounted separately and are excluded from Git and images.

The Mumbai deployment runs two instances of the same prebuilt Guardian image. The public container has no exchange credentials. Its private endpoints are excluded by application configuration and blocked at ingress. The presenter's container is reachable through an authenticated SSH tunnel and HTTPS. Its access token is separate from its backend-only exchange credentials. The private proxy rate-limits API traffic. The adapter pins the official India testnet host, bounds execution size, and requires an approved quote, current portfolio evidence, and fresh quotes. It journals a client order ID before sending and reconciles uncertain outcomes before a retry.

## Run locally

Use Python 3.12, uv, and Node. Run `make setup` and `make check`, then run `make api` and `make web` in separate terminals. Set `GUARDIAN_MARKET_EXPERIENCE=true` for the experience pages. The [environment example](.env.example) contains the names and safe defaults. For recorded replay, mount the authorized archives and set `GUARDIAN_RECORDINGS_DIR`. For private Connected Demo, use `GUARDIAN_MODE=testnet`, a dedicated Delta India Demo key, and a separate presenter token. Store them in a local, ignored file. The [Lightsail runbook](docs/LIGHTSAIL_RUNBOOK.md) covers deployment, recovery, and host checks.

## Risk methodology and evidence

Guardian evaluates the portfolio and counterfactual against shared deterministic stress and modeled return scenarios. Expected shortfall at 95% is the average modeled loss in the worst 5% of scenarios. The Gate combines expected shortfall and estimated costs with concentration and instrument constraints. It evaluates smaller whole-contract sizes when a request breaches a limit. Correlation helps explain overlap but does not independently block a trade. The [risk methods](docs/assumptions.md) describe assumptions.

The V5.1 recorded replay reduced modeled expected shortfall from $363.17 to $180.99 after two simulated reduction fills. In the local authenticated India testnet rehearsal, a one-contract ETHUSD buy filled at $1,383.70. Guardian reconciled the long position and calculated modeled ES95 of $0.7496. A separately approved reduce-only sale filled at $1,383.75 and returned the account to flat with modeled ES95 of $0.00. An independent read-only review showed Resize and Block driven by the loss limit. The signed audit showed only the two approved exchange orders. Sanitized exchange evidence is retained locally outside Git.

The public paper workspace is a shared disposable judge demo, and the Mumbai deployment is single-host. Neither modeled scenarios nor testnet fills guarantee production behavior. Automated exchange strategy submissions, live-money execution, and unsupported hedge instruments are outside this release. See [organizer authorization and V7.2 scope](docs/V7_2_JUDGE_RELEASE.md), [testnet verification](docs/V7_1_CONNECTED_DEMO.md), and the [fallback and cost comparison](docs/INDIA_DEPLOYMENT_PLAN.md).
