# Guardian · Portfolio risk for Delta AlgoHub

## What the trader does

A trader running several bots can double up on the same economic bet without noticing. Guardian combines their positions, estimates the loss of the whole paper book and explains the effect of a proposed change.

1. Open Markets and select an environment. Read the source and clock next to the chart.
2. Activate a Marketplace strategy or build and publish a bot. Open My Strategies to see the resulting positions and simulated fills.
3. In Guardian, check shared exposure, capital usage and expected shortfall. Open Decision Explorer and change order size, portfolio loss limit or concentration.
4. Pause replay and review an intervention quote. Explicitly approve a simulated trim, then compare the confirmed fills and updated risk in the audit.
5. For independent replay experiments, open Market Lab and compare Guardian ON and OFF over the same market interval.

## Architecture and local start

React and Vite render market and portfolio views. FastAPI runs normalized market sessions and paper execution on separate SQLite ledgers. The deterministic risk library reprices the full portfolio across shared scenarios. Connected Demo verifies read access to the Delta India testnet from the server. Production public quotes and testnet permissions are separate.

Use Python 3.12, uv and Node. Run `make setup`. Set `GUARDIAN_MARKET_EXPERIENCE=true` and run `make api` and `make web` in separate shells. See the root README and `.env.example` for configuration. Run `make check` before rehearsal. For the offline demo, start without a private recording path and select Synthetic Simulation. For private read verification, set `GUARDIAN_MODE=testnet` and configure a demo key and secret in backend environment variables. Open Connected Demo and press **Verify testnet access**. Keep the demo account and credentials private.

## Decision method and results

Expected shortfall is the average modeled loss in the worst 5% of scenarios. Decisions compare it, estimated costs and gross concentration with the trader's limits. Scenario losses and historical correlations help explain exposure. A high correlation alone does not block an order. The Explorer tries three smaller whole-contract sizes if the full quantity fails a limit.

The recorded V5.1 paper rehearsal reduced gross exposure from $4,964.92 to $2,474.38. Estimated shortfall moved from $363.17 to $180.99 after two confirmed fills, with about $1.74 in simulated costs. A separate rising-market experiment illustrates the trade-off. The reduced book ended below the unmanaged book because it had less exposure to further gains.

## Value and safeguards

Guardian gives Marketplace and Trading Bot users a way to check whether a second strategy actually diversifies their book. A pilot could measure conversion to a second strategy, repeat use and retained trading volume. The business case in [V7 readiness](V7_READINESS.md) distinguishes hypothetical fee effects from prototype results.

All execution demonstrated in the current release is simulated. The kill switch, explicit approval and reconciled fills protect the paper workflow. The authenticated testnet view verifies available read endpoints. Exchange-backed lifecycle and hosted judging are pending. Synthetic risk scenarios do not predict market outcomes. Not financial advice.
