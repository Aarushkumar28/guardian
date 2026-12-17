# Guardian

**See how your trading bots affect the risk of your whole account.**

Two algorithms can use different signals and still buy the same asset. Guardian shows when those positions amplify one another, estimates what a new trade would change, and previews ways to reduce exposure.

Built for the **Delta Exchange × Techfest IIT Bombay Algo Trading Innovation Challenge**.

- [Open the hosted demo](https://guardian-mumbai.duckdns.org/)
- [Read the two-page panelist guide](docs/PANELIST_README.md)
- [View the verified Mumbai release](https://github.com/Aarushkumar28/guardian/releases/tag/lightsail-6a498b8c3ed6)

## Start here

Open **Markets** for Delta India prices. In **My strategies**, choose **Rehearse Portfolio** and select **Strongest up day · 2026-12-06**. The hosted verification produced **33 simulated fills** from strategy rules. Open **Guardian** to see which strategies overlap, pause the replay to preview a position reduction, and choose **Return to Live** when finished.

The public demo uses paper trades. The private presenter verified a separate, approved entry and reduce-only exit on Delta India testnet. The testnet account was reconciled to flat and writes were disabled afterward. Production real-money execution is disabled.

For setup and architecture, see the [technical README for the deployed revision](https://github.com/Aarushkumar28/guardian/blob/6a498b8c3ed6503fc03014ba75fd813600cdecc5/README.md). Guardian’s risk estimates are not financial advice.
