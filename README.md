# Guardian

Guardian is a portfolio-level risk desk for retail traders who run several strategies on Delta Exchange (Algo Marketplace and Trading Bot webhooks). It fingerprints each strategy, maps collisions between them, previews counterfactual risk, and enforces per-strategy risk budgets.

> **Not financial advice.** Guardian is a simulated risk-management prototype. Nothing in this repository places real-money orders. All figures are computed from synthetic or explicitly labelled data.

## Status

Marketplace and Custom Trading Bots share a paper ledger for historical replay and opt-in live Delta market data. Guardian compares backtests, historical paper and live paper separately. The original risk desk is available in Synthetic Stress Lab. See [development status](docs/DEVELOPMENT_STATUS.md) and [data and backtest methods](docs/market-data.md).

## Quickstart

```bash
make setup
make check
make api      # API on :8000, one terminal
make web      # web on :5173, a second terminal
```

To use **Marketplace** and **My Strategies**, first ingest a finalized BTC and ETH historical window:

```sh
uv run python scripts/ingest_history.py --start 2026-06-14T00:00:00Z --end 2026-12-11T00:00:00Z
```

The command stores observed candles in `data/market.db`. Open a Marketplace listing to backtest it or subscribe with paper capital. Create a shared session in **My Strategies**, start the subscriptions, and advance the historical clock. See [paper replay workflows and conventions](docs/historical-paper.md). Public data access is used for ingestion. Both replay environments run locally.

Local Docker demo (fully offline):

```bash
make demo     # http://localhost:8080
```

Probe the Delta India testnet public endpoints (read-only, no credentials):

```bash
uv run python scripts/check_delta.py --out /tmp/guardian-delta-check.json
```

## Layout

- `packages/risk` — pure deterministic risk maths (pricing, scenarios, tail risk, collisions, fingerprint, regime, budget, ladder, confidence).
- `packages/sim` — synthetic market paths, four demo strategies, deterministic replay clock.
- `packages/delta` — read-only Delta Exchange client, websocket stream, attribution.
- `apps/api` — FastAPI application, Guardian Gate, explainer, audit, persistence.
- `apps/web` — React dashboard.
- `scripts` — Delta connectivity probe, demo seeding, headless replay.

## Documentation

- [Guardian website guide for teammates](docs/TEAM_GUIDE.md) — start here if you are new to trading or presenting the demo
- `docs/assumptions.md` — decisions and open questions
- `docs/architecture.md` — architecture and data flow (Phase 7)
- `docs/demo-script.md` — three-minute demo (Phase 7)

## Disclaimer

Guardian is not financial advice and does not execute real-money trades. Use at your own risk.

## Phase 3 demonstration

Run `uv run python scripts/run_phase3_demo.py` after importing the two historical datasets. It creates an isolated demo paper account and prints the measured historical and sequential results. See [the workflow and quantitative methodology](docs/strategy-intelligence.md).

## Live paper trading

Run `GUARDIAN_LIVE_PAPER_ENABLED=true make api`, then select **My Strategies → Start live paper session**. The browser gets observed, finalized BTCUSD and ETHUSD candles from the local API. Orders and fills are simulated. See [live setup, fill timing and recovery](docs/live-paper.md).

Use **Trade** for manual positions in the shared paper account. **Guardian** checks the resulting book alongside running strategies. See [unified paper portfolio mechanics](docs/paper-portfolio.md).

## Disposable Render demo

[Open the hosted Guardian demo](https://guardian-paper-demo.onrender.com/). On a cold start, Render has to wake the instance and Guardian has to rebuild the synthetic replay cache. The live paper feed is enabled. No historical datasets ship with the hosted image, so historical paper replay and backtests require a local installation with ingested data.

Deploy the demo branch as a Docker web service with `infra/Dockerfile.render` and health check `/api/healthz`. One process serves the browser, the same-origin `/api` and the shared market replay from the bundled four-asset Delta India recording. Use the Free instance and a fresh filesystem. The hosted paper account is shared, starts empty, and loses state on restart. Leave exchange and gate credentials unset. The local Docker Compose demo and its volume remain the persistent local option.

The [Render setup link](https://render.com/deploy?repo=https%3A%2F%2Fgithub.com%2FAarushkumar28%2FCarni-4%2Ftree%2Fcodex%2Fphase5-render-demo) opens the free demo Blueprint from the dedicated branch.
