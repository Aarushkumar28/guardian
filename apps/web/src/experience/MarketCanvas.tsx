import { useEffect, useRef, useState } from "react";
import {
  createChart,
  CandlestickSeries,
  ColorType,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import {
  cash,
  pct,
  clock,
  assetName,
  useFrame,
  type Bar,
  type Page,
} from "./api";

export function Spark({ values }: { values: number[] }) {
  if (!values.length) return null;
  const low = Math.min(...values),
    span = Math.max(...values) - low;
  const points = values
    .map(
      (v, i) =>
        `${(i * 120) / Math.max(1, values.length - 1)},${span ? 31 - ((v - low) * 28) / span : 17}`,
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
function Candles({ bars, symbol }: { bars: Bar[]; symbol: string }) {
  const el = useRef<HTMLDivElement>(null);
  const series = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const fitted = useRef(false);
  const chartRef = useRef<ReturnType<typeof createChart> | null>(null);
  useEffect(() => {
    if (!el.current) return;
    const chart = createChart(el.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "#fff" },
        textColor: "#526068",
      },
      grid: { vertLines: { visible: false }, horzLines: { color: "#edf0f1" } },
      rightPriceScale: { borderVisible: false },
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
        borderVisible: false,
        fixLeftEdge: true,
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
    return () => {
      chart.remove();
      series.current = null;
      fitted.current = false;
    };
  }, [symbol]);
  useEffect(() => {
    series.current?.setData(
      bars.map((b) => ({ ...b, time: b.time as UTCTimestamp })),
    );
    if (!fitted.current && bars.length) {
      chartRef.current?.timeScale().fitContent();
      fitted.current = true;
    }
  }, [bars, symbol]);
  return (
    <div
      ref={el}
      className="tape-candles"
      role="img"
      aria-label={`${symbol} hourly candlesticks, forming in five-minute steps`}
    />
  );
}
export function MarketCanvas({ go }: { go: (page: Page) => void }) {
  const market = useFrame();
  const [selected, select] = useState("BTCUSD");
  const frame = market.data;
  const active = frame?.assets[selected];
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
              key={a.price}
              className={a.spark.at(-2)! > a.price ? "tick-down" : "tick-up"}
            >
              {cash(a.price)}
            </strong>
            <Spark values={a.spark} />
            <small>
              {a.change > 0 ? "+" : ""}
              {pct(a.change)} · 24h
            </small>
          </button>
        ))}
      </div>
      <div className="trading-floor">
        <section className="glass-panel">
          <div className="chart-caption">
            <h2>
              {assetName(selected)} <small>/ USD</small>
            </h2>
            <span>1h candles · UTC</span>
          </div>
          {active && <Candles bars={active.candles} symbol={selected} />}
        </section>
        <aside className="activity-panel">
          <h2>Paper executions</h2>
          {frame?.activity.length ? (
            <ol>
              {frame.activity.map((fill) => (
                <li key={fill.id}>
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
