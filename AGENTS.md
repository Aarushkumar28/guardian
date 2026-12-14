# Guardian: agent rules

Guardian is a portfolio-level risk desk for retail traders who run several algos on Delta Exchange (Algo Marketplace + Trading Bot). Hackathon build for Techfest x Delta Exchange, finals 15-18 Dec 2026. Priority order: working end-to-end demo > correctness of risk numbers > breadth > polish.

## Hard rules
- AI explains, code decides. Every risk number comes from deterministic code in packages/risk. The LLM only turns structured facts into one sentence; it never places orders and never invents numbers.
- Never invent data or results. Anything simulated is labelled simulated in code, API responses and UI. No hardcoded demo figures: every number on screen is computed.
- Safety defaults: ENFORCEMENT=suggest. Guardian-initiated orders are reduce-only, simulated, decision-gated, idempotent (client_order_id), never assumed filled (reconcile order state), and blocked when the kill switch is on. User paper entries are recorded in a separate simulated paper ledger, never forwarded anywhere or merged into the replay stream, and treated as MANUAL exposure (suggest-only, never auto-reduced). Real-money execution is out of scope. Default API keys are read-only.
- Secrets come from env vars only; never log or commit them.
- packages/risk is pure: no network, no wall clock, no randomness without an explicit seed argument.
- Not financial advice: keep the disclaimer in the UI footer and README.

## Conventions
- Python 3.12 with uv, ruff, mypy (strict on packages/risk), pytest, hypothesis. TypeScript strict with Vite, React, Tailwind.
- Type hints on everything; docstring with the formula for every risk function; small functions; no global state.
- Write tests with the code. Run `make check` before saying a task is done, and report what you ran and the result.
- Small commits with clear messages. Do not refactor unrelated code. Add a dependency only with a one-line reason in the commit message.
- If a requirement is ambiguous, choose the simplest option, record the assumption in docs/assumptions.md, and continue. Ask only when blocked.
- A cached settings loader (`get_settings`) is the only permitted global state.

## Commands (keep current)
- make setup | make check (ruff, mypy, pytest, web lint, tsc) | make dev (api + web) | make replay (headless demo run) | make demo (docker compose up)
