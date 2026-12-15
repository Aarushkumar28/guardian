import { useEffect, useRef } from "react";
import {
  createChart,
  LineSeries,
  createSeriesMarkers,
  ColorType,
  type UTCTimestamp,
} from "lightweight-charts";
import type { PricePoint } from "../api/types";
import { CHART_COLORS, ZERO, TIME_UNITS } from "../constants";
export function PriceChart({ points }: { points: PricePoint[] }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!host.current || !points.length) return;
    const chart = createChart(host.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: CHART_COLORS.background },
        textColor: CHART_COLORS.text,
      },
      grid: {
        vertLines: { color: CHART_COLORS.grid },
        horzLines: { color: CHART_COLORS.grid },
      },
      timeScale: { timeVisible: true, borderColor: CHART_COLORS.border },
      rightPriceScale: { borderColor: CHART_COLORS.border },
    });
    const series = chart.addSeries(LineSeries, {
      color: CHART_COLORS.primary,
      pointMarkersVisible: false,
      crosshairMarkerVisible: false,
    });
    const time = (p: PricePoint) =>
      (Date.parse(p.ts) / TIME_UNITS.millisecondsPerSecond) as UTCTimestamp;
    series.setData(points.map((p) => ({ time: time(p), value: p.price })));
    const markers = createSeriesMarkers(
      series,
      points
        .filter((p) => p.daily_point)
        .map((p) => ({
          time: time(p),
          position: "inBar" as const,
          shape: "circle" as const,
          color: CHART_COLORS.marker,
        })),
    );
    chart.timeScale().fitContent();
    return () => {
      markers.detach();
      chart.remove();
    };
  }, [points]);
  return (
    <div>
      <div
        ref={host}
        role="img"
        aria-label="Model-generated replay price line, daily markers only"
        className="price-chart"
      />
      {points.length === ZERO ? <p>No price samples available.</p> : null}
      <p className="muted">
        Lightweight Charts™ by TradingView, Inc. Local chart library;
        attribution link opens TradingView only when selected.
      </p>
      <a href="/chart-license.txt">Chart license and attribution notice</a>
    </div>
  );
}
