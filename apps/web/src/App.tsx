import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api/client";
import { demoApi } from "./api/demo";
import {
  paperApi,
  PAPER_QUERY,
  PAPER_UI,
  type PaperInstance,
} from "./api/paper";
import { usePaperRisk } from "./api/usePaperRisk";
import {
  intelligence,
  INTELLIGENCE_UI,
  type CompareSeed,
} from "./api/intelligence";
import { MarketExperience } from "./experience/MarketExperience";
import { LiveMarketDashboard } from "./screens/LiveMarketDashboard";
import { Marketplace } from "./screens/Marketplace";
import { TradingBot } from "./screens/TradingBot";
import { Intelligence } from "./screens/Intelligence";
import { MyStrategies, PaperPortfolio } from "./screens/HistoricalPaper";
import { PaperRiskPanel, PaperTrade } from "./screens/PaperTrade";
import { PortfolioExposure } from "./screens/PortfolioExposure";
import { SettingsScreen } from "./screens/Settings";
import { Audit } from "./screens/Audit";
import { ActionError, Loading, UsageBar } from "./components/DeskUI";
import { ComparisonChart } from "./components/ComparisonChart";
import { EquityCurve } from "./components/EquityCurve";
import { FIT_SAME_BET, ONE, TIME_UNITS, ZERO } from "./constants";
import { utc } from "./format";

const screens = ["My Algorithms", "Add & Check", "Guardian Report"] as const;

function dateAt(ts: number) {
  return utc(new Date(ts * TIME_UNITS.millisecondsPerSecond).toISOString());
}

function AlgoCard({
  item,
  amount,
}: {
  item: PaperInstance;
  amount: (n: number) => string;
}) {
  const queries = useQueryClient();
  const detail = useQuery({
    queryKey: [...PAPER_QUERY, "card", item.id, item.latest?.ts],
    queryFn: () => paperApi.detail(item.id),
    enabled: !!item.latest,
  });
  const control = useMutation({
    mutationFn: () =>
      paperApi.strategyControl(
        item.id,
        item.status === "running"
          ? "pause"
          : item.status === "paused"
            ? "resume"
            : "start",
      ),
    onSuccess: () => queries.invalidateQueries({ queryKey: PAPER_QUERY }),
  });
  const total =
    (item.latest?.equity ?? item.allocated_capital) - item.allocated_capital;
  const latest = item.latest;
  const midnight = latest
    ? new Date(latest.ts * TIME_UNITS.millisecondsPerSecond).setUTCHours(
        ZERO, ZERO, ZERO, ZERO,
      ) / TIME_UNITS.millisecondsPerSecond
    : undefined;
  const opening =
    midnight === undefined
      ? undefined
      : detail.data?.equity.slice().reverse().find((mark) => mark.ts <= midnight);
  return (
    <article className="panel">
      <small>
        {item.source_type === "MARKETPLACE" ? "Marketplace" : "My bot"} ·{" "}
        {item.status}
      </small>
      <h3>{item.name}</h3>
      <p>
        Today (UTC){" "}
        <strong>{latest && opening ? amount(latest.equity - opening.equity) : "—"}</strong>
      </p>
      <p>
        Total profit or loss <strong>{amount(total)}</strong>
      </p>
      {!!detail.data?.equity.length && (
        <EquityCurve compact points={detail.data.equity} />
      )}
      <p>
        {item.latest_signal
          ? `Last signal ${item.latest_signal.side} · ${dateAt(item.latest_signal.ts)}`
          : "Waiting for the first signal."}
      </p>
      {item.status !== "stopped" && (
        <button disabled={control.isPending} onClick={() => control.mutate()}>
          {item.status === "running"
            ? "Pause"
            : item.status === "paused"
              ? "Resume"
              : "Start"}
        </button>
      )}
      {control.error && <ActionError error={control.error} />}
    </article>
  );
}

export default function App() {
  const config = useQuery({queryKey:["paper-demo","config"],queryFn:demoApi.config});
  const startLive = config.data?.live_market_default &&
    !new URLSearchParams(window.location.search).has("market");
  useEffect(() => {
    if (!startLive) return;
    const target = new URL(window.location.href);
    target.searchParams.set("market", "live");
    window.location.replace(target);
  }, [startLive]);
  if (config.isPending || startLive) return <Loading />;
  if (config.isError) return <ActionError error={config.error} />;
  return config.data.market_experience ? <MarketExperience /> : <DeskWorkspace />;
}

export function DeskWorkspace() {
  const queries = useQueryClient();
  const [selectedScreen, setScreen] =
    useState<(typeof screens)[number] | "Live Market">();
  const [addSource, setAddSource] = useState("marketplace");
  const [autonomy, setAutonomy] = useState("suggest");
  const [reviewCut, setReviewCut] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [seed, setSeed] = useState<CompareSeed>();
  const risk = usePaperRisk();
  const settings = useQuery({
    queryKey: ["desk", "settings"],
    queryFn: ({ signal }) => api.settings(signal),
    refetchInterval: PAPER_UI.riskPollMs,
  });
  const config = useQuery({
    queryKey: ["paper-demo", "config"],
    queryFn: demoApi.config,
  });
  const liveWorkspace = config.data?.live_workspace === true;
  const live = risk.data?.execution_mode === "live_paper" || liveWorkspace;
  const screen = selectedScreen ?? (liveWorkspace ? "Live Market" : "My Algorithms");
  const comparisonMode = live ? "live" : "paper";
  const navigation = liveWorkspace ? ["Live Market", ...screens] as const : screens;
  const instances = useQuery({
    queryKey: [...PAPER_QUERY, "algorithms", risk.data?.snapshot_id],
    queryFn: ({ signal }) => paperApi.subscriptions(signal),
    enabled: !!risk.data,
  });
  const active = instances.data?.items.filter((item) => !item.released) ?? [];
  const advice = useQuery({
    queryKey: ["paper-demo", "advice", risk.data?.snapshot_id, risk.data?.quote_status],
    queryFn: demoApi.advice,
    enabled: screen === "Guardian Report" && !!risk.data?.market_as_of,
  });
  const samples = useQuery({
    queryKey: ["paper-demo", "eligible", risk.data?.snapshot_id],
    queryFn: () => intelligence.eligible(comparisonMode),
    enabled:
      active.length >= INTELLIGENCE_UI.pairSize && !!risk.data?.market_as_of,
  });
  const series =
    samples.data?.items.filter((item) => active.some((x) => x.id === item.id)) ?? [];
  const ids = series.map((item) => item.id);
  const input = {
    mode: comparisonMode,
    ids,
    frequency: "1h",
    days: null,
    method: "pearson",
    rolling_window: INTELLIGENCE_UI.rollingHourly[ZERO],
  } as const;
  const portfolioComparison = useQuery({
    queryKey: ["paper-demo", "matrix", risk.data?.snapshot_id, ids],
    queryFn: () => intelligence.matrix(input),
    enabled:
      series.length === active.length &&
      series.length > INTELLIGENCE_UI.pairSize &&
      series.length <= INTELLIGENCE_UI.matrixLimit,
  });
  const compared = useQuery({
    queryKey: [
      "paper-demo",
      "pair",
      risk.data?.snapshot_id,
      series.map((item) => item.id),
    ],
    queryFn: () => intelligence.pair(input),
    enabled:
      series.length === active.length &&
      series.length === INTELLIGENCE_UI.pairSize,
  });
  async function refresh() {
    await Promise.all([
      queries.invalidateQueries({ queryKey: PAPER_QUERY }),
      queries.invalidateQueries({ queryKey: ["paper-demo"] }),
    ]);
  }
  const playback = useMutation({
    mutationFn: (action: "open" | "step") =>
      action === "open"
        ? demoApi.open().then(() => undefined)
        : demoApi.step(autonomy === "auto").then(() => undefined),
    onSuccess: () => {
      setScreen("Guardian Report");
      return refresh();
    },
  });
  const decision = useMutation({
    mutationFn: (action: "approve" | "reject") =>
      demoApi.decide(advice.data!.suggestion!.snapshot_id, action),
    onSuccess: refresh,
  });
  const conversion = config.data;
  function amount(n: number) {
    const inr = conversion?.currency === "INR";
    return new Intl.NumberFormat(inr ? "en-IN" : "en-US", {
      style: "currency",
      currency: inr ? "INR" : "USD",
      maximumFractionDigits: ZERO,
    }).format(n * (inr ? conversion.rate : ONE));
  }
  const clock = risk.data?.market_as_of ?? (live ? null : conversion?.latest);
  const locked = !settings.data || settings.data.kill_switch;
  const view = risk.data?.report;
  const suggestion = advice.data?.suggestion;
  const pair = compared.data;
  const rho = pair?.pearson.value;
  const bets =
    active.length === ONE
      ? ONE
      : (pair?.effective_bets ?? portfolioComparison.data?.effective_bets);
  const equityLines = pair?.strategies.map((item, index) => ({
    label: item.name,
    color: index === ZERO ? "#3485a4" : "#ae6bbe",
    points: pair.normalized_equity.map((point) => ({
      ts: point.ts,
      value: index === ZERO ? point.left : point.right,
    })),
  }));

  function compare(id: string) {
    setSeed({ id, mode: "backtest" });
    setScreen("Guardian Report");
  }
  return (
    <div className={`app terminal guardian-workflow${liveWorkspace ? " live-workspace" : ""}`}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header>
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            G
          </span>
          <h1>Guardian</h1>
        </div>
        {clock && (
          <span className="demo-clock">{live ? "Live market" : "Recorded market"} · {dateAt(clock)}</span>
        )}
        <div className="account-actions">
          <details className="provenance">
            <summary>Paper</summary>
            <div>
              <p>Trades are simulated. No real orders are sent.</p>
              <p>
                {live
                  ? "Live paper uses finalized Delta India market candles."
                  : "Market replay uses recorded Delta India candles."} Marketplace creators are fictional.
              </p>
              {conversion?.currency === "INR" && (
                <p>
                  Display conversion from {conversion.source},{" "}
                  {conversion.rate_date}. ₹{conversion.rate} per USD.
                </p>
              )}
            </div>
          </details>
          <button onClick={() => setSettingsOpen(!settingsOpen)}>
            Kill switch:{" "}
            {settings.data
              ? settings.data.kill_switch
                ? "ON"
                : "off"
              : "checking"}
          </button>
        </div>
      </header>
      <nav aria-label="Primary">
        {navigation.map((item) => (
          <button
            key={item}
            aria-current={screen === item ? "page" : undefined}
            onClick={() => {
              setScreen(item);
              setSettingsOpen(false);
            }}
          >
            {item}
          </button>
        ))}
      </nav>
      <main id="main" tabIndex={-ONE}>
        {settingsOpen &&
          (settings.data ? (
            <SettingsScreen settings={settings.data} />
          ) : (
            <Loading />
          ))}
        {!settingsOpen && (
          <>
            <div className="area-title">
              <h2>{screen}</h2>
              {screen === "My Algorithms" && (
                <button
                  className="primary"
                  onClick={() => setScreen("Add & Check")}
                >
                  Add or test an algorithm
                </button>
              )}
            </div>
            {screen === "Live Market" && <LiveMarketDashboard kill={locked} openStrategies={() => setScreen("My Algorithms")} />}
            {screen === "My Algorithms" && (
              <>
                <section className="panel">
                  <h3>Your algorithms together</h3>
                  <p>
                    {active.length
                      ? bets == null
                        ? active.length > INTELLIGENCE_UI.matrixLimit
                          ? "Open the report to compare your algorithms in smaller groups."
                          : "Collecting enough shared history to compare your algorithms."
                        : `${active.length} algorithms, about ${Math.round(bets)} separate bets.`
                      : live
                        ? "Start a Marketplace algorithm or custom bot to compare their risk."
                        : "Run the recorded demo to see how Guardian compares strategies."}
                  </p>
                  <button onClick={() => setScreen("Guardian Report")}>
                    See report
                  </button>
                </section>
                <div className="algo-grid">
                  {active.map((item) => (
                    <AlgoCard key={item.id} item={item} amount={amount} />
                  ))}
                </div>
                {!live && !risk.data?.session_id && (
                  <button
                    disabled={locked || playback.isPending}
                    onClick={() => playback.mutate("open")}
                  >
                    {playback.isPending
                      ? "Preparing replay…"
                      : "Open recorded demo"}
                  </button>
                )}
                <details className="panel">
                  <summary>Account and replay details</summary>
                  <MyStrategies
                    liveOnly={liveWorkspace}
                    onCompare={(id, otherId, mode) => {
                      setSeed({ id, otherId, mode });
                      setScreen("Guardian Report");
                    }}
                  />
                  {!live && <PaperPortfolio />}
                </details>
                {live && (
                  <details className="panel">
                    <summary>Positions, balances and trade history</summary>
                    <PaperPortfolio />
                  </details>
                )}
                <details className="panel">
                  <summary>Manual paper trade</summary>
                  <PaperTrade
                    kill={locked}
                    openStrategies={() => setScreen("My Algorithms")}
                  />
                </details>
              </>
            )}
            {screen === "Add & Check" && (
              <>
                <div className="subnav">
                  <button
                    aria-pressed={addSource === "marketplace"}
                    onClick={() => setAddSource("marketplace")}
                  >
                    Marketplace
                  </button>
                  <button
                    aria-pressed={addSource === "bot"}
                    onClick={() => setAddSource("bot")}
                  >
                    My bot
                  </button>
                </div>
                {addSource === "bot" ? (
                  <>
                    <details className="panel">
                      <summary>TradingView paper alerts</summary>
                      <p>
                        Pause a custom strategy in recorded replay, then submit
                        an alert for the current recorded time. The paper engine
                        evaluates the order at the next candle.
                      </p>
                      <p>
                        {conversion?.webhook_enabled
                          ? "Alert intake enabled"
                          : "Alert intake can be enabled by the paper host."}
                      </p>
                      <code>
                        {window.location.origin}/api/paper-webhook/tradingview
                      </code>
                      <pre>
                        {JSON.stringify(
                          {
                            secret: "YOUR_PAPER_WEBHOOK_SECRET",
                            signal_id: "YOUR_UNIQUE_SIGNAL_ID",
                            subscription_id: "YOUR_PAPER_SUBSCRIPTION_ID",
                            cursor: risk.data?.market_as_of ?? null,
                            side: "buy",
                          },
                          null,
                          INTELLIGENCE_UI.pairSize,
                        )}
                      </pre>
                    </details>
                    <TradingBot onCompare={compare} />
                  </>
                ) : (
                  <Marketplace onCompare={compare} />
                )}
              </>
            )}
            {screen === "Guardian Report" && (
              <>
                <section className="panel">
                  <h3>
                    {bets == null
                      ? "How your strategies behave together"
                      : `About ${Math.round(bets)} separate bets`}
                  </h3>
                  {rho != null && (
                    <p>
                      {rho >= FIT_SAME_BET
                        ? "The two strategies tend to move together."
                        : "The two strategies have different return patterns."}
                    </p>
                  )}
                  {equityLines?.length ? (
                    <ComparisonChart
                      label={live ? "Live paper strategy equity, rebased" : "Recorded paper strategies, rebased equity"}
                      series={equityLines}
                    />
                  ) : null}
                  {view ? (
                    <>
                      <p>
                        Bad-stretch loss <strong>{amount(view.es95)}</strong>{" "}
                        against {amount(risk.data!.budget)}
                      </p>
                      {live && (
                        <div className="risk-visual" data-level={risk.data!.ladder_level?.toLowerCase()}>
                          <div className="risk-ring" aria-hidden="true" style={{
                            background: `conic-gradient(var(--risk-color) ${Math.min(ONE, view.es95 / risk.data!.budget)}turn, var(--wash) 0)`
                          }} />
                          <strong>{view.es95 >= risk.data!.budget ? "Over your limit" : "Within your limit"}</strong>
                        </div>
                      )}
                      {!live && <UsageBar
                        id="paper-risk"
                        utilisation={view.es95 / risk.data!.budget}
                        level={
                          risk.data!.ladder_level?.toLowerCase() ?? "green"
                        }
                      />}
                      <details>
                        <summary>What does this mean?</summary>
                        <p>
                          Average loss among the worst simulated two-day
                          scenarios. Exact amounts and contributions are in
                          report details.
                        </p>
                      </details>
                    </>
                  ) : (
                    <p>{live ? "Connect Live Market to check your paper risk." : "Start a paper replay to check your risk."}</p>
                  )}
                </section>
                {!live && <section className="panel">
                  <h3>Recorded market replay</h3>
                  <label>
                    Paper action mode{" "}
                    <select
                      value={autonomy}
                      onChange={(event) => {
                        setAutonomy(event.target.value);
                        setReviewCut(false);
                      }}
                    >
                      <option value="suggest">Review before approving</option>
                      <option value="one_tap">One-tap approval</option>
                      {conversion?.auto_enabled && (
                        <option value="auto">
                          Auto cut on next replay shock
                        </option>
                      )}
                    </select>
                  </label>

                  <button
                    disabled={
                      locked || playback.isPending || decision.isPending
                    }
                    onClick={() =>
                      playback.mutate(risk.data?.session_id ? "step" : "open")
                    }
                  >
                    {playback.isPending
                      ? "Replaying…"
                      : risk.data?.session_id
                        ? "Step to next shock day"
                        : "Open recorded demo"}
                  </button>
                </section>}
                {live && (
                  <details className="panel">
                    <summary>Concentration and exposure overlap</summary>
                    <PortfolioExposure />
                  </details>
                )}
                {suggestion && (
                  <section className="panel">
                    <h3>Reduce open positions</h3>
                    <p>{suggestion.reason}</p>
                    <p>
                      Estimated bad-stretch loss {amount(suggestion.before)} →{" "}
                      {amount(suggestion.after)}
                    </p>
                    {live ? (
                      <p>Review open positions and pause strategies before making changes. This suggestion does not place orders.</p>
                    ) : <div className="subnav">
                      <button
                        className="primary"
                        disabled={locked || decision.isPending}
                        onClick={() =>
                          autonomy === "suggest" && !reviewCut
                            ? setReviewCut(true)
                            : decision.mutate("approve")
                        }
                      >
                        {autonomy === "suggest" && !reviewCut
                          ? "Review paper cut"
                          : "Approve paper cut"}
                      </button>
                      <button
                        disabled={locked || decision.isPending}
                        onClick={() => decision.mutate("reject")}
                      >
                        Reject
                      </button>
                    </div>}
                  </section>
                )}
                {decision.data && (
                  <p role="status">
                    {decision.data.status === "executed"
                      ? "Paper reduction filled."
                      : "Suggestion rejected."}
                  </p>
                )}
                <details className="panel">
                  <summary>Action history</summary>
                  {advice.data?.history.length ? (
                    <ul>
                      {advice.data.history.map((event) => (
                        <li key={event.id}>
                          {event.type === "paper_executed"
                            ? "Paper cut filled"
                            : event.type === "paper_rejected"
                              ? "Suggestion rejected"
                              : "Reduction suggested"}{" "}
                          · {utc(event.ts)}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p>Replay a shock day to generate decisions here.</p>
                  )}
                  <Audit />
                </details>
                <details className="panel" open={seed ? true : undefined}>
                  <summary>Show risk and comparison details</summary>
                  <PaperRiskPanel />
                  {!live && <PortfolioExposure />}
                  <Intelligence seed={seed} />
                </details>
                <p className="muted">
                  Estimated from past data, not a promise. Not financial advice.
                </p>
              </>
            )}
            {playback.error && <ActionError error={playback.error} />}
            {decision.error && <ActionError error={decision.error} />}
          </>
        )}
      </main>
    </div>
  );
}
