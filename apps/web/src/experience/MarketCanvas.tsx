import {
  chartStyle,
  resetViewport,
  utcLabel,
} from "../components/financialChart";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  createChart,
  createSeriesMarkers,
  type ISeriesMarkersPluginApi,
  type Time,
  CandlestickSeries,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import {
  cash,
  pct,
  clock,
  assetName,
  useFrame,
  type Frame,
  type Bar,
  type Page,
} from "./api";

export function Spark({ values }: { values: number[] }) {
  if (!values.length) return null;
  const center = (Math.max(...values) + Math.min(...values)) / 2;
  const span = Math.max(
    Math.max(...values) - Math.min(...values),
    Math.abs(center) * 0.005,
  );
  const low = center - span / 2;
  const points = values
    .map(
      (v, i) =>
        `${(i * 120) / Math.max(15, values.length - 1)},${span ? 31 - ((v - low) * 28) / span : 17}`,
    )
    .join(" ");
  return (
    <svg
      viewBox="0 0 120 34"
      preserveAspectRatio="none"
      aria-hidden="true"
      className="tiny-curve"
    >
      <polyline points={points} />
    </svg>
  );
}
export function Candles({
  bars,
  symbol,
  hours,
  activity,
  description,
}: {
  bars: Bar[];
  symbol: string;
  hours: number;
  activity: Frame["activity"];
  description?: string;
}) {
  const el = useRef<HTMLDivElement>(null);
  const [readout, showReadout] = useState("");
  const series = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const last = useRef<number | undefined>(undefined);
  const markers = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const chartRef = useRef<ReturnType<typeof createChart> | null>(null);
  useEffect(() => {
    if (!el.current) return;
    const chart = createChart(el.current, {
      ...chartStyle,
      localization: {
        timeFormatter: (time: number) => utcLabel.format(time * 1000) + " UTC",
      },
    });
    chartRef.current = chart;
    series.current = chart.addSeries(CandlestickSeries, {
      upColor: "#008774",
      downColor: "#ac5762",
      wickUpColor: "#008774",
      wickDownColor: "#ac5762",
      borderVisible: false,
      priceFormat: {
        type: "price",
        precision: symbol === "XRPUSD" ? 4 : 2,
        minMove: symbol === "XRPUSD" ? 0.0001 : 0.01,
      },
    });
    const plot = series.current;
    chart.subscribeCrosshairMove(({ time, seriesData }) => {
      const value = seriesData.get(plot);
      showReadout(
        typeof time === "number" && value && "open" in value
          ? `${utcLabel.format(time * 1000)} UTC · O ${cash(value.open)} · H ${cash(value.high)} · L ${cash(value.low)} · C ${cash(value.close)}`
          : "",
      );
    });
    markers.current = createSeriesMarkers(series.current, []);
    return () => {
      chart.remove();
      series.current = null;
      last.current = undefined;
    };
  }, [symbol, hours]);
  useEffect(() => {
    if (!series.current) return;
    if (!bars.length) {
      series.current.setData([]);
      last.current = undefined;
      return;
    }
    const stamp = last.current;
    if (stamp === undefined || !bars.some((b) => b.time === stamp)) {
      series.current.setData(
        bars.map((b) => ({ ...b, time: b.time as UTCTimestamp })),
      );
      const chart = chartRef.current;
      if (chart && stamp === undefined) resetViewport(chart, bars.length, 96);
    } else {
      for (const b of bars)
        if (b.time >= stamp)
          series.current.update({ ...b, time: b.time as UTCTimestamp });
    }
    last.current = bars.at(-1)?.time;
  }, [bars, symbol, hours]);
  useEffect(() => {
    markers.current?.setMarkers(
      activity
        .filter((f) => f.symbol === symbol)
        .map((f) => ({
          time: (Math.floor(f.ts / (hours * 3600)) *
            hours *
            3600) as UTCTimestamp,
          position:
            f.side.toLowerCase() === "buy"
              ? ("belowBar" as const)
              : ("aboveBar" as const),
          shape:
            f.side.toLowerCase() === "buy"
              ? ("arrowUp" as const)
              : ("arrowDown" as const),
          color: "#34587d",
          text: f.name,
        }))
        .filter((m) => bars.some((b) => b.time === m.time))
        .sort((a, b) => a.time - b.time),
    );
  }, [activity, bars, symbol, hours]);
  return (
    <div className="financial-chart">
      <div
        ref={el}
        className="tape-candles"
        role="img"
        aria-label={
          description ??
          `${symbol} ${hours < 1 ? hours * 60 + " minutes" : hours + " hours"} · candlesticks in UTC`
        }
      />
      <button
        onClick={() => {
          if (chartRef.current)
            resetViewport(chartRef.current, bars.length, 96);
        }}
      >
        Return to latest
      </button>
      <small className="chart-readout">
        {readout || (bars.length < 4 ? "Limited candle history" : "\u00a0")}
      </small>
    </div>
  );
}
export function MarketCanvas({
  go,
  trade,
}: {
  go: (page: Page) => void;
  trade: (symbol: "BTCUSD" | "ETHUSD") => void;
}) {
  const market = useFrame();
  const [selected, select] = useState("BTCUSD");
  const frame = market.data;
  const active = frame?.assets[selected];
  const [hours, setHours] = useState(1);
  const bars = useMemo(() => {
    const source = active?.raw_candles ?? active?.candles ?? [];
    const result: Bar[] = [];
    for (const bar of source) {
      const time = Math.floor(bar.time / (hours * 3600)) * hours * 3600;
      const end = result.at(-1);
      if (!end || end.time !== time) result.push({ ...bar, time });
      else {
        end.high = Math.max(end.high, bar.high);
        end.low = Math.min(end.low, bar.low);
        end.close = bar.close;
      }
    }
    return result;
  }, [active?.candles, active?.raw_candles, hours]);
  return (
    <>
      <h1 className="market-head">
        Markets move.
        <br />
        Your strategies <em>adapt.</em>
      </h1>
      {market.isError && (
        <p role="alert">
          Market connection interrupted.{" "}
          <button onClick={() => void market.refetch()}>Retry</button>
        </p>
      )}
      {!frame && market.isPending && <p role="status">Opening the market…</p>}
      <div className="asset-ribbon">
        {Object.entries(frame?.assets ?? {}).map(([symbol, a]) => (
          <button
            key={symbol}
            className="asset-ticket"
            aria-pressed={selected === symbol}
            onClick={() => select(symbol)}
          >
            <span>
              {assetName(symbol)} <small>USD</small>
            </span>
            <strong
              className={
                a.price !== null && (a.spark.at(-2) ?? a.price) > a.price
                  ? "tick-down"
                  : "tick-up"
              }
            >
              {a.price === null ? "Waiting for data" : cash(a.price)}
            </strong>
            <Spark values={a.spark} />
            <small>
              {a.change === null
                ? "Latest market price"
                : `${a.change > 0 ? "+" : ""}${pct(a.change)} · 24h`}
            </small>
          </button>
        ))}
      </div>
      <div className="trading-floor">
        <section className="glass-panel">
          <div className="chart-caption">
            <h2>
              {assetName(selected)}{" "}
              <small>
                / USD ·{" "}
                {selected === "BTCUSD" || selected === "ETHUSD"
                  ? "Paper trading"
                  : "Observation only"}
              </small>
            </h2>
            <label>
              UTC candles{" "}
              <select
                aria-label="Candle timeframe"
                value={hours}
                onChange={(e) => setHours(Number(e.target.value))}
              >
                <option value={1 / 12} disabled={!active?.raw_candles?.length}>
                  5 minutes
                </option>
                <option value={0.25} disabled={!active?.raw_candles?.length}>
                  15 minutes
                </option>
                <option value={1}>1 hour</option>
                <option value={4}>4 hours</option>
              </select>
            </label>
          </div>
          <small>
            Display interval only · strategies evaluate five-minute candle
            closes · UTC
          </small>
          {active && frame && (
            <Candles
              bars={bars}
              symbol={selected}
              hours={hours}
              activity={frame.activity}
            />
          )}
          {selected === "BTCUSD" || selected === "ETHUSD" ? (
            <details>
              <summary>Paper orders</summary>
              <button onClick={() => trade(selected)}>
                Open paper order ticket
              </button>
            </details>
          ) : (
            <small>Market data only</small>
          )}
        </section>
        <aside className="activity-panel">
          <h2>Paper executions</h2>
          {frame?.activity.length ? (
            <ol>
              {frame.activity.map((fill, slot) => (
                <li key={slot}>
                  <b>
                    {fill.side} · {assetName(fill.symbol)}
                  </b>
                  <span>{fill.name}</span>
                  <small>
                    {clock(fill.ts)} UTC · {cash(fill.price)}
                  </small>
                </li>
              ))}
            </ol>
          ) : (
            <p>
              Your first paper fill will appear here when a strategy signals or
              you place a trade.
            </p>
          )}
        </aside>
      </div>
      <section className="choose-trade">
        <h2>How do you want to trade?</h2>
        <div className="choice-grid">
          <article className="choice market-choice">
            <div className="sculpture" aria-hidden="true">
              <i />
              <i />
              <i />
            </div>
            <h3>Explore Marketplace</h3>
            <p>Discover and activate ready-to-run trading strategies.</p>
            <button onClick={() => go("Marketplace")}>
              Explore strategies ↗
            </button>
          </article>
          <article className="choice build-choice">
            <div className="rule-art" aria-hidden="true">
              <i />
              <span />
              <i />
              <span />
              <i />
            </div>
            <h3>Build Your Own</h3>
            <p>Create a trading strategy that follows your own rules.</p>
            <button onClick={() => go("Build a bot")}>Build a bot ↗</button>
          </article>
        </div>
      </section>
    </>
  );
}
