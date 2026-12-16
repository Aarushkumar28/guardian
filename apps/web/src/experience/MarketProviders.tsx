import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { PAPER_QUERY, paperApi } from "../api/paper";
import { request } from "../api/client";
import { ComparisonChart } from "../components/ComparisonChart";
import { ActionError } from "../components/DeskUI";
import { Candles } from "./MarketCanvas";
import { cash, pct, type Bar } from "./api";

type Series = { ts: number; value: number }[];
type LiveMarket = {
  enabled: boolean;
  state: string;
  session_id: string | null;
  as_of: number | null;
  prices: Record<string, number>;
  bars: Record<string, Bar[]>;
};
type ScenarioRun = {
  strategy: string;
  second_strategy?: string;
  start: number;
  end: number;
  warmup_bars: number;
  costs: number;
  frames: {
    time: number;
    close: number;
    equity: number;
    contracts: number;
    strategies?: Record<string, number>;
  }[];
  fills: {
    ts: number;
    side: string;
    contracts: number;
    price: number;
    strategy?: string;
  }[];
};
type Scenario = {
  playable: boolean;
  observed: boolean;
  source: string;
  license?: string;
  checksum: string;
  category: string;
  observations: number;
  max_drawdown: number;
  volatility_per_bar: number;
  label: string;
  start: number;
  end: number;
  change: number;
  prices: Series;
  reference: string | null;
};
const utc = (ts: number) =>
  new Date(ts * 1000).toISOString().slice(0, 16).replace("T", " ") + " UTC";
const endpoint = "/live-paper/market";

type Observation = { value: number; timestamp_us: number };
type Quote = Partial<
  Record<
    | "forming_open"
    | "forming_high"
    | "forming_low"
    | "forming_close"
    | "last_trade"
    | "mark"
    | "bid"
    | "ask"
    | "forming_volume"
    | "funding_rate",
    Observation
  >
>;

export function LiveSourceStatus() {
  const market = useQuery({
    queryKey: [endpoint],
    queryFn: ({ signal }) =>
      request<LiveMarket>(endpoint, undefined, "GET", signal),
    refetchInterval: 5000,
  });
  const data = market.data;
  return (
    <span aria-label="Exchange source status">
      LIVE · Delta India ·{" "}
      {market.isError
        ? "Connection interrupted"
        : !data
          ? "Connecting…"
          : !data.enabled
            ? "Feed unavailable"
            : data.state.replaceAll("_", " ")}
      {data?.as_of && <> · Last finalized {utc(data.as_of)}</>}
    </span>
  );
}
const liveSymbols = ["BTCUSD", "ETHUSD", "SOLUSD", "XRPUSD"] as const;
const noBars: Bar[] = [];

function useExchangeQuotes<T>(
  select: (data: { symbols: Record<string, Quote> }) => T,
) {
  return useQuery({
    queryKey: ["live-paper", "quotes"],
    queryFn: ({ signal }) =>
      request<{ symbols: Record<string, Quote> }>(
        "/live-paper/quotes",
        undefined,
        "GET",
        signal,
      ),
    refetchInterval: 1000,
    select,
  });
}

function AssetTicket({
  symbol,
  selected,
  previousClose,
  onClick,
}: {
  symbol: string;
  selected: boolean;
  previousClose?: number;
  onClick: () => void;
}) {
  const query = useExchangeQuotes((data) => data.symbols[symbol]?.last_trade);
  const trade = !query.isError ? query.data : undefined;
  const price = trade?.value ?? previousClose;
  return (
    <button
      className="asset-ticket live-ticket"
      aria-pressed={selected}
      onClick={onClick}
    >
      <span>
        {symbol.replace("USD", "")} <small>/ USD</small>
      </span>
      <strong>{price === undefined ? "—" : cash(price)}</strong>
      {!trade && price !== undefined && <small>Last finalized close</small>}
      <small>
        {symbol === "BTCUSD" || symbol === "ETHUSD"
          ? "Paper tradable"
          : "Watch only"}
      </small>
    </button>
  );
}

function ExchangeQuote({ symbol, bars }: { symbol: string; bars: Bar[] }) {
  const [minutes, setMinutes] = useState(5);
  const query = useExchangeQuotes((data) => data.symbols[symbol]);
  const fields = query.isError ? undefined : query.data;
  const last = fields?.last_trade;
  const close = fields?.forming_close;
  const open = fields?.forming_open;
  const high = fields?.forming_high;
  const low = fields?.forming_low;
  const displayed = useMemo(() => {
    if (
      close &&
      open &&
      high &&
      low &&
      [open, high, low].every((x) => x.timestamp_us === close.timestamp_us) &&
      high.value >= Math.max(open.value, close.value) &&
      low.value <= Math.min(open.value, close.value)
    ) {
      const time = Math.floor(close.timestamp_us / 300_000_000) * 300;
      const previous = bars.at(-1);
      if (!previous || time === previous.time + 300)
        return [
          ...bars,
          {
            time,
            open: open.value,
            high: high.value,
            low: low.value,
            close: close.value,
          },
        ];
    }
    return bars;
  }, [bars, close, open, high, low]);
  const chartBars = useMemo(() => {
    if (minutes === 5) return displayed;
    const result: Bar[] = [];
    for (const bar of displayed) {
      const time = Math.floor(bar.time / (minutes * 60)) * minutes * 60;
      const current = result.at(-1);
      if (!current || current.time !== time) result.push({ ...bar, time });
      else {
        current.high = Math.max(current.high, bar.high);
        current.low = Math.min(current.low, bar.low);
        current.close = bar.close;
      }
    }
    return result;
  }, [displayed, minutes]);
  const finalBar = bars.at(-1);
  const price = last?.value ?? finalBar?.close;
  const cutoff = (finalBar?.time ?? 0) - 86400;
  const reference = bars.find((bar) => bar.time === cutoff);
  const change = price !== undefined && reference && reference.close > 0
    ? (price / reference.close - 1) * 100
    : null;
  return (
    <section aria-label="Current exchange quote">
      <div className="chart-caption">
        <div>
          <h2>{symbol.replace("USD", " / USD")}</h2>
          <strong className="big-number">{price === undefined ? "Price unavailable" : cash(price)}</strong>
          {!last && finalBar && <small>Last finalized close</small>}
          {change !== null && <p>{change >= 0 ? "+" : ""}{change.toFixed(2)}% over 24h</p>}
        </div>
        <label>
          Timeframe
          <select aria-label="Candle timeframe" value={minutes} onChange={(event) => setMinutes(Number(event.target.value))}>
            <option value={5}>5 minutes</option>
            <option value={15}>15 minutes</option>
            <option value={60}>1 hour</option>
          </select>
        </label>
      </div>
      {chartBars.length ? (
        <Candles
          symbol={symbol}
          bars={chartBars}
          hours={minutes / 60}
          activity={[]}
          description={symbol + " " + minutes + "-minute Delta India candlesticks"}
        />
      ) : <p role="status">Waiting for exchange candles.</p>}
      <p className="muted">
        {displayed.length > bars.length ? "Latest candle is forming." : "Showing finalized candles."} Strategies evaluate on finalized five-minute candles.
      </p>
      <details>
        <summary>Quote details</summary>
        {last && <p>Last trade observed at {new Date(last.timestamp_us / 1000).toISOString()}</p>}
      <dl>
        {(
          [
            ["mark", "Mark"],
            ["bid", "Best bid"],
            ["ask", "Best ask"],
            ["forming_volume", "Current candle volume (contracts)"],
            ["funding_rate", "Funding rate (%)"],
          ] as const
        ).map(([key, label]) => (
          <div key={key}>
            <dt>{label}</dt>
            <dd>
              {fields?.[key]?.value.toLocaleString(undefined, {
                maximumFractionDigits: 8,
              }) ?? "—"}
            </dd>
          </div>
        ))}
      </dl>
      </details>
    </section>
  );
}

export function LiveValuation() {
  const query = useQuery({
    queryKey: ["live-paper", "valuation"],
    queryFn: ({ signal }) =>
      request<{
        available: boolean;
        market_timestamp_us: number;
        equity: number;
        unrealized_pnl: number;
        gross_exposure: number;
        es95: number;
      }>("/live-paper/valuation", undefined, "GET", signal),
    refetchInterval: 5000,
  });
  const value = query.data;
  return (
    <section className="glass-panel" aria-label="Live mark valuation">
      <h2>Portfolio at exchange marks</h2>
      {value?.available && !query.isError ? (
        <>
          <p>{utc(value.market_timestamp_us / 1_000_000)}</p>
          <div className="g-controls">
            {(
              [
                ["Equity", value.equity],
                ["Open P&L", value.unrealized_pnl],
                ["Gross exposure", value.gross_exposure],
                ["Expected shortfall (95%)", value.es95],
              ] as const
            ).map(([label, amount]) => (
              <div key={label}>
                <small>{label}</small>
                <strong>{cash(amount)}</strong>
              </div>
            ))}
          </div>
        </>
      ) : (
        <p>Waiting for synchronized prices and fresh position marks.</p>
      )}
    </section>
  );
}

export function LiveMarketPanel({
  trade,
  marketplace,
  bot,
  strategies,
}: {
  trade: (symbol: "BTCUSD" | "ETHUSD") => void;
  marketplace: () => void;
  bot: () => void;
  strategies: () => void;
}) {
  const [symbol, select] = useState("BTCUSD");
  const market = useQuery({
    queryKey: [endpoint],
    queryFn: ({ signal }) =>
      request<LiveMarket>(endpoint, undefined, "GET", signal),
    refetchInterval: 5000,
  });
  const start = useMutation({
    mutationFn: () => request("/live-paper/session", {}),
    onSuccess: () => market.refetch(),
  });
  const subscriptions = useQuery({
    queryKey: [...PAPER_QUERY, "subscriptions"],
    queryFn: ({ signal }) => paperApi.subscriptions(signal),
    enabled: Boolean(market.data?.session_id),
    refetchInterval: 5000,
  });
  const active = subscriptions.data?.items.filter((item) => item.status !== "stopped") ?? [];
  const signals = active
    .filter((item) => item.instrument === symbol && item.latest_signal)
    .sort((a, b) => (b.latest_signal?.ts ?? 0) - (a.latest_signal?.ts ?? 0))
    .slice(0, 4);
  const frame = market.data;
  return (
    <section className="live-markets guardian-stack">
      <h1>Markets</h1>
      {frame && !frame.enabled && (
        <p>
          Live market is unavailable in this environment.{" "}
          <a href="?market=synthetic">Open synthetic scenarios</a>.
        </p>
      )}
      {frame?.enabled && !frame.session_id && (
        <div className="g-controls">
          <p role="status">Waiting for the live market to open.</p>
          <button disabled={start.isPending} onClick={() => start.mutate()}>
            Connect live market
          </button>
        </div>
      )}
      <ActionError error={start.error ?? market.error} />
      {frame?.enabled && (
        <>
          <div className="asset-ribbon">
            {liveSymbols.map((id) => (
              <AssetTicket
                key={id}
                symbol={id}
                selected={id === symbol}
                previousClose={frame.bars[id]?.at(-1)?.close}
                onClick={() => select(id)}
              />
            ))}
          </div>
          <div className="trading-floor">
            <section className="glass-panel">
              <ExchangeQuote
                symbol={symbol}
                bars={frame.bars[symbol] ?? noBars}
              />
            </section>
            <aside className="g-panel live-market-actions v4-stack">
              <h2>Paper trading</h2>
              {(symbol === "BTCUSD" || symbol === "ETHUSD") && (
                <button
                  className="action"
                  disabled={!frame.session_id}
                  onClick={() => trade(symbol)}
                >
                  Open {symbol} paper order
                </button>
              )}
              {symbol !== "BTCUSD" && symbol !== "ETHUSD" && <p>Market data only for this asset.</p>}
              <h3>Strategy activity</h3>
              {subscriptions.isError ? <ActionError error={subscriptions.error} /> : signals.length ? (
                <ul className="market-signals">
                  {signals.map((item) => item.latest_signal && (
                    <li key={item.id}>
                      <strong>{item.name}</strong>
                      <span>{item.latest_signal.side} · {utc(item.latest_signal.ts)}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>{active.length ? "No strategy signal for this asset yet." : "Activate a paper strategy to see its signals here."}</p>
              )}
              {active.length ? <button onClick={strategies}>View my strategies</button> : (
                <div className="g-controls">
                  <button onClick={marketplace}>Explore Marketplace</button>
                  <button onClick={bot}>Build a bot</button>
                </div>
              )}
            </aside>
          </div>
          {active.length > 0 && <LiveValuation />}
        </>
      )}
    </section>
  );
}

type ScenarioExperiment = {
  on: ScenarioRun & {
    intervention: { fill: ScenarioRun["fills"][number] | null };
    interventions?: {
      strategy: string;
      fill: ScenarioRun["fills"][number] | null;
    }[];
  };
  off: ScenarioRun;
  equity_difference: number;
  cost_difference: number;
};

function RegimeComparison({ environment }: { environment: string }) {
  const query = useQuery({
    queryKey: ["experience", "regime-compare", environment],
    queryFn: ({ signal }) =>
      request<{
        items: {
          label: string;
          rho: { value: number | null; count: number };
          aligned: { value: number | null; count: number };
          joint_loss_frequency: number | null;
          left_pnl: number;
          right_pnl: number;
        }[];
      }>(
        `/experience/historical-library/compare?left=btc-breakout&right=btc-mean-reversion&environment=${environment}`,
        undefined,
        "GET",
        signal,
      ),
    staleTime: Infinity,
  });
  const pnlScale = Math.max(
    0,
    ...(query.data?.items.flatMap((row) => [
      Math.abs(row.left_pnl),
      Math.abs(row.right_pnl),
    ]) ?? []),
  );
  return (
    <section>
      <h3>Compare BTC breakout and mean reversion by scenario</h3>
      <p>
        Simulated P&L from $10,000 per strategy. Pearson uses five-minute
        returns across the full interval or only while both strategies held
        positions. Single-day samples describe these windows only.
      </p>
      <ActionError error={query.error} />
      {query.data && (
        <>
          <div className="regime-mosaic">
            {query.data.items.map((row) => (
              <article key={row.label}>
                <h4>{row.label}</h4>
                <div className="regime-performance">
                  {(
                    [
                      ["Breakout", row.left_pnl],
                      ["Reversion", row.right_pnl],
                    ] as const
                  ).map(([label, value]) => (
                    <div key={label}>
                      <span>{label}</span>
                      <div className="pnl-axis" aria-hidden="true">
                        <i
                          data-negative={value < 0}
                          style={{
                            width:
                              (pnlScale
                                ? (Math.abs(value) / pnlScale) * 50
                                : 0) + "%",
                          }}
                        />
                      </div>
                      <strong>{cash(value)}</strong>
                    </div>
                  ))}
                </div>
                <div className="regime-cells">
                  {(
                    [
                      ["All intervals", row.aligned],
                      ["Both exposed", row.rho],
                    ] as const
                  ).map(([label, stat]) => (
                    <div
                      key={label}
                      style={{
                        background:
                          stat.value == null
                            ? "#f5f6f7"
                            : `rgba(${stat.value < 0 ? "96,159,245" : "0,166,138"},${0.12 + 0.46 * Math.abs(stat.value)})`,
                      }}
                    >
                      <small>{label}</small>
                      <strong>{stat.value?.toFixed(2) ?? "Unavailable"}</strong>
                      <small>n={stat.count}</small>
                    </div>
                  ))}
                </div>
                <label>
                  Both lost ·{" "}
                  {row.joint_loss_frequency == null
                    ? "Unavailable"
                    : pct(row.joint_loss_frequency)}
                  {row.joint_loss_frequency != null && (
                    <meter min={0} max={1} value={row.joint_loss_frequency} />
                  )}
                </label>
              </article>
            ))}
          </div>
          <details>
            <summary>Detailed interval statistics</summary>
            <div className="lab-table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Scenario</th>
                    <th>Breakout</th>
                    <th>Mean reversion</th>
                    <th>All intervals</th>
                    <th>Exposed intervals</th>
                    <th>Both lost</th>
                  </tr>
                </thead>
                <tbody>
                  {query.data.items.map((row) => (
                    <tr key={row.label}>
                      <th>{row.label}</th>
                      <td>{cash(row.left_pnl)}</td>
                      <td>{cash(row.right_pnl)}</td>
                      {[row.aligned, row.rho].map((value, index) => (
                        <td
                          key={index}
                          data-correlation={
                            value.value !== null
                              ? value.value >= 0
                                ? "positive"
                                : "negative"
                              : undefined
                          }
                        >
                          {value.value?.toFixed(2) ?? "Unavailable"}{" "}
                          <small>n={value.count}</small>
                        </td>
                      ))}
                      <td>
                        {row.joint_loss_frequency == null
                          ? "—"
                          : pct(row.joint_loss_frequency)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  );
}

function ScenarioPlayback({
  scenario,
  environment,
  blind,
}: {
  scenario: Scenario;
  environment: string;
  blind: boolean;
}) {
  const [cursor, setCursor] = useState(0);
  const [running, setRunning] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [tab, setTab] = useState("Replay");
  const experiment = useMutation({
    mutationFn: (body: {
      strategy: string;
      second_strategy?: string;
      capital: number;
      decision_at: number;
    }) =>
      request<ScenarioExperiment>(
        `/experience/historical-library/experiment?environment=${environment}`,
        {
          ...body,
          checksum: scenario.checksum,
          approved: true,
        },
      ),
    onSuccess: () => setTab("Compare Results"),
  });
  const run = useMutation({
    mutationFn: (form: FormData) =>
      request<ScenarioRun>(
        `/experience/historical-library/replay?environment=${environment}`,
        {
          checksum: scenario.checksum,
          capital: Number(form.get("capital")),
          strategy: form.get("strategy"),
          second_strategy: form.get("second_strategy") || null,
        },
      ),
    onSuccess: (_, form) => {
      setCapital(Number(form.get("capital")));
      experiment.reset();
      setCursor(0);
      setRunning(true);
    },
  });
  const [capital, setCapital] = useState(10000);
  const frames = run.data?.frames;
  const size = frames?.length ?? 0;
  const frame = frames?.[cursor - 1];
  useEffect(() => {
    if (!running || cursor >= size) return;
    const timer = window.setInterval(
      () => setCursor((current) => Math.min(size, current + 1)),
      500 / speed,
    );
    return () => window.clearInterval(timer);
  }, [running, speed, cursor, size]);
  return (
    <section>
      <nav className="lab-tabs" aria-label="Scenario workspace">
        {["Replay", "Strategies", "Guardian", "Compare Results"].map((name) => (
          <button
            key={name}
            aria-current={name === tab ? "page" : undefined}
            onClick={() => setTab(name)}
          >
            {name}
          </button>
        ))}
      </nav>
      {tab === "Replay" && !blind && (
        <ComparisonChart
          label="Scenario market closes"
          series={[
            { label: "BTCUSD", color: "#187c70", points: scenario.prices },
          ]}
        />
      )}
      <div hidden={tab !== "Replay"}>
        <h3>Replay this scenario</h3>
        <form
          className="g-controls"
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            run.mutate(form);
          }}
        >
          <label>
            Starting paper capital (USD)
            <input
              name="capital"
              type="number"
              min="1"
              max="50000"
              defaultValue="10000"
              required
            />
          </label>
          <label>
            Strategy
            <select name="strategy">
              <option value="btc-breakout">BTC Channel Breakout</option>
              <option value="btc-momentum">BTC Momentum</option>
              <option value="btc-mean-reversion">BTC Mean Reversion</option>
            </select>
          </label>
          <label>
            Second strategy
            <select name="second_strategy">
              <option value="">Single strategy</option>
              <option value="btc-momentum">BTC Momentum</option>
              <option value="btc-mean-reversion">BTC Mean Reversion</option>
              <option value="btc-breakout">BTC Channel Breakout</option>
            </select>
          </label>
          <button disabled={run.isPending}>Run isolated paper replay</button>
        </form>
        <ActionError error={run.error} />
      </div>
      {tab !== "Replay" && !run.data && (
        <p>
          Start a paper replay in Replay to inspect positions and executions.
        </p>
      )}
      {run.data && (
        <>
          {tab === "Replay" && (
            <>
              <p>
                Simulated execution · Warm-up from {run.data.warmup_bars}{" "}
                completed candles before trading begins.
              </p>
              <progress
                value={cursor}
                max={size}
                aria-label="Replay progress"
              />
              <div className="g-controls">
                <button
                  disabled={cursor >= size}
                  onClick={() => setRunning(!running)}
                >
                  {running && cursor < size ? "Pause" : "Resume"}
                </button>
                <button
                  onClick={() => {
                    setCursor(0);
                    setRunning(false);
                  }}
                >
                  Restart
                </button>
                <label>
                  Playback speed
                  <select
                    value={speed}
                    onChange={(event) => setSpeed(Number(event.target.value))}
                  >
                    {[1, 5, 10].map((value) => (
                      <option key={value} value={value}>
                        {value}×
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <p>
                {utc(frame?.time ?? run.data.start)} ·{" "}
                {frame ? cash(frame.equity) + " paper equity" : "Ready"}
                {frame && <> · {frame.contracts} BTC contracts</>}
              </p>
              <div className="replay-plots">
                {blind && cursor > 0 && (
                  <ComparisonChart
                    label="Revealed market closes"
                    series={[
                      {
                        label: "BTCUSD",
                        color: "#008774",
                        points: run.data.frames
                          .slice(0, cursor)
                          .map((row) => ({ ts: row.time, value: row.close })),
                      },
                    ]}
                  />
                )}
                {cursor > 0 && (
                  <ComparisonChart
                    label="Simulated portfolio equity"
                    series={[
                      {
                        label: "Equity",
                        color: "#3c679f",
                        points: run.data.frames
                          .slice(0, cursor)
                          .map((row) => ({ ts: row.time, value: row.equity })),
                      },
                    ]}
                  />
                )}
              </div>
            </>
          )}
          {tab === "Strategies" && (
            <>
              <h2>Strategy positions</h2>
              <div className="outcome-grid">
                {[run.data.strategy, run.data.second_strategy]
                  .filter((id): id is string => !!id)
                  .map((id) => (
                    <article key={id}>
                      <small>{id}</small>
                      <strong>
                        {frame?.strategies?.[id] ??
                          (frame && !run.data?.second_strategy
                            ? frame.contracts
                            : 0)}{" "}
                        contracts
                      </strong>
                    </article>
                  ))}
              </div>
              <p>
                Starting capital {cash(capital)} ·{" "}
                {run.data.second_strategy
                  ? "Split equally between strategies"
                  : "Single strategy allocation"}
              </p>
              {frame && (
                <p>
                  Portfolio P&L at {utc(frame.time)} ·{" "}
                  {cash(frame.equity - capital)}
                </p>
              )}
              <small>
                The scenario engine exposes confirmed trades and positions.
                Per-strategy signals and marked P&L are unavailable at this
                cursor.
              </small>
              <h3>Simulated executions</h3>
              {!run.data.fills.some((f) => frame && f.ts < frame.time) && (
                <p>No confirmed fills at this replay time.</p>
              )}
              <ul>
                {run.data.fills
                  .filter((fill) => frame && fill.ts < frame.time)
                  .slice(-6)
                  .reverse()
                  .map((fill) => (
                    <li key={`${fill.ts}-${fill.strategy ?? "single"}`}>
                      {utc(fill.ts)} · {fill.strategy ?? run.data?.strategy} ·{" "}
                      {fill.side} {fill.contracts} contracts at{" "}
                      {cash(fill.price)}
                    </li>
                  ))}
              </ul>
              {cursor === size && (
                <p>Total simulated fees and slippage {cash(run.data.costs)}</p>
              )}
            </>
          )}
        </>
      )}
      {tab === "Guardian" && run.data && (
        <section className="risk-context">
          <small>Isolated paper portfolio</small>
          <h2>{frame?.contracts ?? 0} BTC contracts</h2>
          <p>
            {frame?.strategies &&
            Object.values(frame.strategies).every((q) => q > 0)
              ? "Both strategies carry long BTC exposure."
              : "Exposure follows confirmed simulated fills."}
          </p>
          <p>
            Portfolio expected shortfall is unavailable in isolated scenarios.
            Pause at an eligible position to compare a half-size trim.
          </p>
          {cursor < size && (
            <button onClick={() => setRunning(!running)}>
              {running ? "Pause replay" : "Resume replay"}
            </button>
          )}
        </section>
      )}
      {tab === "Guardian" &&
        run.data &&
        frame &&
        !running &&
        cursor < size &&
        (frame.strategies
          ? Object.values(frame.strategies).every((quantity) => quantity >= 2)
          : frame.contracts >= 2) && (
          <button
            disabled={experiment.isPending || run.isPending}
            onClick={() =>
              experiment.mutate({
                strategy: run.data!.strategy,
                second_strategy: run.data!.second_strategy,
                capital,
                decision_at: frame.time,
              })
            }
          >
            Approve simulated 50% trim experiment
          </button>
        )}
      <ActionError error={experiment.error} />
      {tab === "Compare Results" && experiment.data && (
        <section>
          <h4>Same market. Same strategies. Different outcomes.</h4>
          <p>Retrospective, user-approved experiment · Simulated</p>
          <div className="outcome-grid">
            {(["on", "off"] as const).map((mode) => {
              const result = experiment.data[mode],
                end = result.frames.at(-1)!;
              return (
                <article key={mode}>
                  <small>Guardian {mode.toUpperCase()}</small>
                  <strong>{cash(end.equity)}</strong>
                  <dl>
                    {[
                      ["Starting capital", cash(capital)],
                      ["Net P&L", cash(end.equity - capital)],
                      ["Total execution costs", cash(result.costs)],
                      ["Simulated fills", result.fills.length],
                      ["Remaining contracts", end.contracts],
                    ].map(([label, value]) => (
                      <div key={label}>
                        <dt>{label}</dt>
                        <dd>{value}</dd>
                      </div>
                    ))}
                  </dl>
                </article>
              );
            })}
          </div>
          <p>
            Reducing exposure limits participation in both subsequent gains and
            losses.
          </p>
          {(
            experiment.data.on.interventions ?? [
              {
                strategy: experiment.data.on.strategy,
                ...experiment.data.on.intervention,
              },
            ]
          ).map((receipt) => (
            <p key={receipt.strategy}>
              {receipt.fill
                ? `Confirmed simulated sale of ${receipt.fill.contracts} contracts at ${utc(receipt.fill.ts)} · ${receipt.strategy}`
                : `No eligible trim filled · ${receipt.strategy}`}
            </p>
          ))}
          <details>
            <summary>Simulated execution audit</summary>
            {(["on", "off"] as const).map((mode) => (
              <section key={mode}>
                <h3>Guardian {mode.toUpperCase()}</h3>
                <ul>
                  {experiment.data[mode].fills.map((fill, i) => (
                    <li key={i}>
                      {utc(fill.ts)} ·{" "}
                      {fill.strategy ?? experiment.data[mode].strategy} ·{" "}
                      {fill.side} {fill.contracts} at {cash(fill.price)}
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </details>
          <p>
            Final equity difference {cash(experiment.data.equity_difference)} ·
            Cost difference {cash(experiment.data.cost_difference)}
          </p>
          <ComparisonChart
            label="Simulated Guardian ON and OFF equity"
            series={[
              {
                label: "Guardian ON",
                color: "#008774",
                points: experiment.data.on.frames.map((f) => ({
                  ts: f.time,
                  value: f.equity,
                })),
              },
              {
                label: "Guardian OFF",
                color: "#3c679f",
                points: experiment.data.off.frames.map((f) => ({
                  ts: f.time,
                  value: f.equity,
                })),
              },
            ]}
          />
        </section>
      )}
      {tab === "Compare Results" && (
        <>
          {!experiment.data && (
            <p>
              Approve an eligible trim in Guardian to compare both paths on the
              same market.
            </p>
          )}
          {!blind || (size > 0 && cursor === size) || experiment.data ? (
            <RegimeComparison environment={environment} />
          ) : (
            <p>
              Cross-scenario results unlock after blind playback ends. Market
              exploration includes the full interval.
            </p>
          )}
        </>
      )}
    </section>
  );
}

export function HistoricalMarketLibrary({
  synthetic = false,
}: {
  synthetic?: boolean;
}) {
  const [selection, select] = useState<string>();
  const [blind, setBlind] = useState(true);
  const environment = synthetic ? "synthetic" : "configured";
  const library = useQuery({
    queryKey: ["experience", "historical-library", environment],
    queryFn: () =>
      request<{ items: Scenario[] }>(
        `/experience/historical-library?environment=${environment}`,
      ),
    staleTime: Infinity,
  });
  const items =
    library.data?.items.filter((item) =>
      synthetic ? !item.observed : item.observed,
    ) ?? [];
  const item = items.find((item) => item.checksum === selection);
  const chart = (item: Scenario) => (
    <ComparisonChart
      label={
        item.label +
        (item.observed ? " recorded closes" : " model-generated closes")
      }
      series={[{ label: "BTCUSD", color: "#3c679f", points: item.prices }]}
    />
  );
  return (
    <section className="market-lab">
      <ActionError error={library.error} />
      {item ? (
        <>
          <button onClick={() => select(undefined)}>Back to scenarios</button>
          <header className="lab-heading">
            <div>
              <small>
                {item.category} · {item.observed ? "Recorded" : "Synthetic"}
              </small>
              <h1>{item.label}</h1>
              <p>
                {utc(item.start)} to {utc(item.end)} · BTCUSD
              </p>
            </div>
          </header>
          <div className="lab-view-switch">
            <button aria-pressed={blind} onClick={() => setBlind(true)}>
              Blind replay
            </button>
            <button aria-pressed={!blind} onClick={() => setBlind(false)}>
              Market exploration
            </button>
          </div>
          {!blind && !item.playable && chart(item)}
          {item.observed && (
            <p>
              <a href={item.source}>Market-data source</a>
              {item.reference && (
                <>
                  {" "}
                  · <a href={item.reference}>Event context</a>
                </>
              )}
              {item.license && (
                <>
                  {" "}
                  · <a href={item.license}>Reuse license</a>
                </>
              )}
            </p>
          )}
          {item.playable ? (
            <ScenarioPlayback
              key={item.checksum + blind}
              scenario={item}
              environment={environment}
              blind={blind}
            />
          ) : (
            <p>
              Chart only. Simulated execution requires verified contract
              metadata.
            </p>
          )}
        </>
      ) : (
        <>
          <header className="lab-heading">
            <div>
              <small>
                {synthetic ? "Model-generated markets" : "Recorded markets"}
              </small>
              <h1>{synthetic ? "Test a market condition" : "Historical scenarios"}</h1>
              {synthetic && <p>Choose a hypothetical market, then run your selected strategies and compare their outcomes with Guardian on and off.</p>}
            </div>
          </header>
          {library.isPending && <p role="status">Loading scenarios…</p>}
          {library.data && !items.length && (
            synthetic ? <p>No synthetic scenarios are available.</p> : (
              <p>No recorded scenarios are available. <a href="?market=synthetic">Try a synthetic scenario</a>.</p>
            )
          )}
          <div className="scenario-gallery">
            {items.map((item) => (
              <article
                key={item.checksum}
                className="scenario-card"
                data-direction={item.change < 0 ? "down" : "up"}
              >
                <small>
                  {item.category} · BTCUSD{item.observed && " · " + utc(item.start).slice(0, 10)}
                </small>
                <h2>{item.label}</h2>
                <p>
                  {item.observed
                    ? "Recorded market data"
                    : "Model-generated prices"}{" "}
                  · {item.observations} candles
                </p>
                {synthetic ? (
                  <details>
                    <summary>Scenario profile</summary>
                    {chart(item)}
                    <p>Model return {pct(item.change)} · Drawdown {pct(item.max_drawdown)}</p>
                  </details>
                ) : (
                  <>
                {chart(item)}
                <a href={item.source}>Market-data source</a>
                <dl>
                  <div>
                    <dt>Return</dt>
                    <dd>{pct(item.change)}</dd>
                  </div>
                  <div>
                    <dt>Drawdown</dt>
                    <dd>{pct(item.max_drawdown)}</dd>
                  </div>
                  <div>
                    <dt>Vol. per candle</dt>
                    <dd>{pct(item.volatility_per_bar)}</dd>
                  </div>
                </dl>
                  </>
                )}
                <button
                  onClick={() => {
                    setBlind(true);
                    select(item.checksum);
                  }}
                >
                  Open scenario
                </button>
              </article>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
