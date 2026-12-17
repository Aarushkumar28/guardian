# Guardian · Portfolio risk for algo traders

**Delta Exchange × Techfest IIT Bombay Algo Trading Innovation Challenge**

[Open the live demo](https://guardian-mumbai.duckdns.org/) · [Verified release and source](https://github.com/Aarushkumar28/guardian/releases/tag/lightsail-6a498b8c3ed6)

## Page 1 · What to try and why it matters

**Two bots can follow different rules and still make the same bet.** If both buy Bitcoin, a drop can hurt both positions at once. Guardian shows that shared risk across the account and lets traders see what changing an order or reducing a position would do before they act.

### Walk through the demo

1. **Markets.** See BTC, ETH, SOL and XRP prices from Delta India. The status beside the chart shows whether the feed is connected. BTC and ETH are available for paper trading. SOL and XRP are watch-only.
2. **Marketplace → Trading Bot → My strategies.** Browse Guardian’s ready-made strategies or build a bot with your own entry and exit rules. My strategies shows allocations, positions and paper fills in one place. The hosted demo already has strategies you can inspect.
3. **Guardian → Strategy Intelligence.** Open Relationships to see which strategies have tended to gain and lose together. Compare that with current exposure to see how much the account currently stands to gain or lose from a move in the same asset.
4. **Rehearse Portfolio.** Choose **Recorded historical event → Strongest up day · 2026-12-06**, then **Watch Replay**. The selected strategies trade against recorded Delta candles in a separate simulated account. Pause on a point with open positions to preview a reduction, or fast-forward to see the result. **Return to Live** restores the live paper portfolio.

### What the hosted rehearsal showed

The verified December 6 run produced **33 simulated fills** from strategy rules. At a paused point in the replay, a **50% position reduction** cut projected tail loss from **$184.15 to $92.08**. That was a preview. You can also open **Manual counterfactual** and change the proposed trade size to see risk recalculate.

## Page 2 · How it works and what we verified

| Environment | Where prices come from | What happens to orders |
| --- | --- | --- |
| **Live paper** | Delta India public market feed | Guardian simulates fills in the shared paper account. |
| **Historical rehearsal** | Recorded Delta India candles with source and timestamps | The same strategy rules generate simulated fills in a separate replay ledger. |
| **Private Connected Demo** | Authenticated Delta India testnet quotes and account data | Delta testnet handles explicitly approved orders. Guardian checks fills and reconciles positions. |

The React interface and Python API run on AWS Lightsail Mumbai. Strategies evaluate completed **five-minute candles**, even when a chart displays a different timeframe. The public service has no exchange credentials. The private presenter uses a separate service and ledger, with testnet writes disabled by default. Production real-money execution is disabled.

**How Guardian decides.** Historical correlation compares whether strategies’ returns moved together over the same observed periods. Current exposure comes from the positions the account actually holds. To estimate **expected shortfall (ES95)**, Guardian applies the same modeled market shocks to the current and proposed portfolios and averages losses in the worst 5% of scenarios. The order gate checks that estimate, order costs and concentration against limits, then returns **Allow**, **Resize** or **Block**.

**Exchange verification.** Delta India testnet confirmed an approved one-contract ETHUSD buy at **$1,350.45** and a separately approved reduce-only sell at **$1,351.30**. Signed account checks confirmed the account was flat afterward, with zero open orders and writes disabled. The public demo does not access that account.

**Limits.** The public live paper account is shared between visitors. The live feed can reconnect, and historical rehearsals can temporarily lose their session if the server restarts. Marketplace offers Guardian’s own strategies. A native Delta Marketplace subscription was outside this prototype. Risk estimates depend on the scenarios and are not financial advice.

[Technical setup and verification](https://github.com/Aarushkumar28/guardian/blob/6a498b8c3ed6503fc03014ba75fd813600cdecc5/README.md) · [Delta Exchange API documentation](https://docs.delta.exchange/)
