import { useEffect, useRef } from "react";
import {
  ColorType,
  createChart,
  LineSeries,
  type UTCTimestamp,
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
  useEffect(() => {
    if (!host.current || !series.some((line) => line.points.length)) return;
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
    for (const line of series) {
      const plot = chart.addSeries(LineSeries, {
        color: line.color,
        lineVisible: !line.markers,
        pointMarkersVisible: !!line.markers,
        lastValueVisible: false,
        priceLineVisible: false,
      });
      plot.setData(
        line.points.map((p) =>
          p.value === null
            ? { time: p.ts as UTCTimestamp }
            : { time: p.ts as UTCTimestamp, value: p.value },
        ),
      );
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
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
