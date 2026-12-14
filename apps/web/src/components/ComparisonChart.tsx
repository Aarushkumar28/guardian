import { useEffect, useRef } from "react";
import {
  ColorType,
  createChart,
  LineSeries,
  type UTCTimestamp,
  type IChartApi,
  type ISeriesApi,
} from "lightweight-charts";
import { CHART, CHART_COLORS, ONE } from "../constants";

export function ComparisonChart({
  label,
  series,
  height = CHART.height,
}: {
  label: string;
  height?: number;
  series: {
    label: string;
    color: string;
    markers?: boolean;
    points: { ts: number; value: number | null }[];
  }[];
}) {
  const host = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const plots = useRef<ISeriesApi<"Line">[]>([]);
  const fitted = useRef(false);
  useEffect(() => {
    if (!host.current) return;
    const chart = createChart(host.current, {
      autoSize: true,
      height,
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
    chartRef.current = chart;
    return () => {
      chart.remove();
      chartRef.current = null;
      plots.current = [];
      fitted.current = false;
    };
  }, [height]);
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    while (plots.current.length > series.length)
      chart.removeSeries(plots.current.pop()!);
    for (const [index, line] of series.entries()) {
      const options = {
        color: line.color,
        lineVisible: !line.markers,
        pointMarkersVisible: !!line.markers,
        lastValueVisible: false,
        priceLineVisible: false,
      };
      const plot = plots.current[index] ?? chart.addSeries(LineSeries, options);
      plots.current[index] = plot;
      plot.applyOptions(options);
      plot.setData(
        line.points.map((p) =>
          p.value === null
            ? { time: p.ts as UTCTimestamp }
            : { time: p.ts as UTCTimestamp, value: p.value },
        ),
      );
    }
    if (!fitted.current && series.some((line) => line.points.length)) {
      chart.timeScale().fitContent();
      fitted.current = true;
    }
  }, [series, height]);
  return (
    <div>
      <div ref={host} className="equity-chart" role="img" aria-label={label} />
      {series.length > ONE && (
        <p className="paper-controls">
          {series.map((line) => (
            <span key={line.label}>
              <span aria-hidden="true" style={{ color: line.color }}>
                ●
              </span>{" "}
              {line.label}
            </span>
          ))}
        </p>
      )}
    </div>
  );
}
