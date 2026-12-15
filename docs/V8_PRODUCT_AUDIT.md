# V8 product audit and workspace architecture

Baseline: Lightsail release 2d50cfab6c065785b9ccfe8923cc6c6c25a05f3c. The numbered screenshots in the V7.2 judge archive document the current public and presenter journeys.

| User task | Reusable implementation | V8 interaction |
|---|---|---|
| Read the market | MarketCanvas for replay, LiveMarketPanel and LiveSourceStatus for exchange observations | Selected asset and chart first, source and clock beside it, activity beneath |
| Choose an algorithm | StrategyShelf, Marketplace, existing backtest and fit endpoints | Strategy → size → portfolio impact → confirm |
| Build a bot | BotStudio and TradingBot | Build → test → review activation, with indicators under advanced settings |
| Monitor strategies | StrategyBook, MyStrategies and LiveValuation | Position, status and P&L first, details and lifecycle actions on demand |
| Understand risk | GuardianBook, Intelligence, Constellation, DecisionExplorer | Overview → drivers → risk preview → intervention. Historical association and current exposure stay separately labelled |
| Experiment | HistoricalMarketLibrary and isolated scenario replay | Choose a condition, inspect playback, compare the same portfolio with and without intervention |
| Present authenticated execution | DeltaDemoStatus and connected order adapter | Verify access → inspect account → review eligible action → approve → reconcile |

## Findings and implementation sequence

1. MarketExperience.go currently redirects every navigation click in synthetic and connected modes to historical replay. Eliminate that implicit portfolio switch first. Only offer destinations that have a real provider implementation.
2. The environment selector is below navigation, and the settings button is labelled solely as a kill switch. Establish shared header controls, stable names and discoverable settings.
3. Live and replay use different accounting and activation services. Share presentation and decision vocabulary while retaining source-specific queries and mutations. Market snapshots, freshness, and ledger scope belong to the provider.
4. Prefer the V5.1 chart-led replay workspace, staged preview and explicit intervention receipt. Move configuration and methodology behind expandable details. Retain detailed analysis in Pro.
5. Test each market source in a local browser with isolated state. Verify stale and empty states, portfolio isolation, preview versus execution, navigation, and small screens. Run regression and rehearsal checks. Obtain visual approval before release.
