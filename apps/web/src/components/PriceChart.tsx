import { useEffect, useRef } from "react";
import {
  createChart,
  LineSeries,
  createSeriesMarkers,
  type UTCTimestamp,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type Time,
} from "lightweight-charts";
import type { PricePoint } from "../api/types";
import { CHART_COLORS, TIME_UNITS } from "../constants";
import {
  chartDisplay,
  chartStyle,
  resetViewport,
  utcLabel,
} from "./financialChart";

export function PriceChart({ points }: { points: PricePoint[] }) {
  const host = useRef<HTMLDivElement>(null);
  const current = useRef<{
    chart: IChartApi;
    series: ISeriesApi<"Line">;
    markers?: ISeriesMarkersPluginApi<Time>;
  } | null>(null);
  useEffect(() => {
    if (!host.current) return;
    const chart = createChart(host.current, {
      ...chartStyle,
      localization: {
        timeFormatter: (ts: number) =>
          utcLabel.format(ts * TIME_UNITS.millisecondsPerSecond) + " UTC",
      },
    });
    const series = chart.addSeries(LineSeries, {
      color: CHART_COLORS.primary,
      pointMarkersVisible: false,
      crosshairMarkerVisible: false,
    });
    current.current = { chart, series };
    return () => {
      current.current?.markers?.detach();
      current.current = null;
      chart.remove();
    };
  }, []);
  useEffect(() => {
    const plot = current.current;
    if (!plot) return;
    const initial = !plot.markers;
    const time = (p: PricePoint) =>
      (Date.parse(p.ts) / TIME_UNITS.millisecondsPerSecond) as UTCTimestamp;
    plot.series.setData(points.map((p) => ({ time: time(p), value: p.price })));
    if (!points.length) return;
    const markers = points
      .filter((p) => p.daily_point)
      .map((p) => ({
        time: time(p),
        position: "inBar" as const,
        shape: "circle" as const,
        color: CHART_COLORS.marker,
      }));
    if (plot.markers) plot.markers.setMarkers(markers);
    else plot.markers = createSeriesMarkers(plot.series, markers);
    if (initial) resetViewport(plot.chart, points.length);
  }, [points]);
  return (
    <div className="financial-chart">
      <div
        ref={host}
        role="img"
        aria-label="Model-generated replay price line, daily markers only"
        className="price-chart"
      />
      {points.length < chartDisplay.sparsePoints && (
        <p>
          {points.length
            ? "Limited price history"
            : "No price samples available."}
        </p>
      )}
      <button
        onClick={() => {
          if (current.current)
            resetViewport(current.current.chart, points.length);
        }}
      >
        Reset view
      </button>
      <p className="muted">Model-generated prices · UTC · daily markers only</p>
      <a href="/chart-license.txt">Chart license and attribution notice</a>
    </div>
  );
}
