import { useEffect, useMemo, useRef, useState } from "react";
import {
  createChart,
  LineSeries,
  LineStyle,
  type UTCTimestamp,
  type IChartApi,
  type ISeriesApi,
  type LineData,
  type WhitespaceData,
  type IPriceLine,
} from "lightweight-charts";
import { CHART, ZERO, ONE, PERCENT, TIME_UNITS } from "../constants";
import {
  appendable,
  chartStyle,
  chartDisplay,
  equityRanges,
  equityBounds,
  resetViewport,
  usd,
  utcLabel,
} from "./financialChart";

type Point = { ts: number; value: number | null };
type Series = {
  label: string;
  color: string;
  markers?: boolean;
  points: Point[];
};
type Datum = LineData | WhitespaceData;
export function ComparisonChart({
  label,
  series,
  height = CHART.height,
  unit = "number",
  compact = false,
  startingEquity,
  fullWindow = false,
}: {
  label: string;
  height?: number;
  series: Series[];
  compact?: boolean;
  unit?: "number" | "price" | "equity" | "percent";
  startingEquity?: number;
  fullWindow?: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const plots = useRef<{ plot: ISeriesApi<"Line">; points: Datum[] }[]>([]);
  const reference = useRef<IPriceLine | null>(null);
  const initialized = useRef(false);
  const [range, select] = useState<number>(fullWindow ? Infinity : ZERO);
  const [detail, zoomDetail] = useState(false);
  const [showReference, toggleReference] = useState(false);
  const [hover, setHover] = useState("");
  const equity = unit === "equity";
  const times = useMemo(
    () =>
      [...new Set(series.flatMap((line) => line.points.map((p) => p.ts)))].sort(
        (a, b) => a - b,
      ),
    [series],
  );
  const first = times[ZERO],
    last = times.at(-ONE);
  function reset(window = range) {
    const chart = chartRef.current;
    if (!chart || last === undefined) return;
    const length =
      window === Infinity || window === ZERO
        ? times.length
        : times.filter((ts) => ts >= last - window).length;
    resetViewport(
      chart,
      times.length,
      window === ZERO ? Math.min(length, chartDisplay.equityWindow) : length,
    );
  }
  useEffect(() => {
    if (!host.current) return;
    const formatValue = (value: number) =>
      unit === "equity" || unit === "price"
        ? usd.format(value)
        : unit === "percent"
          ? value.toFixed(chartDisplay.axisPercentDecimals) + "%"
          : Number(value.toFixed(chartDisplay.digits)).toLocaleString("en-US");
    const chart = createChart(host.current, {
      ...chartStyle,
      height,
      handleScale: !compact,
      handleScroll: !compact,
      layout: { ...chartStyle.layout, attributionLogo: !compact },
      timeScale: { ...chartStyle.timeScale, visible: !compact },
      rightPriceScale: { ...chartStyle.rightPriceScale, visible: !compact },
      localization: {
        timeFormatter: (ts: number) =>
          utcLabel.format(ts * TIME_UNITS.millisecondsPerSecond) + " UTC",
        priceFormatter: formatValue,
      },
    });
    chartRef.current = chart;
    if (!compact)
      chart.subscribeCrosshairMove(({ time, seriesData }) => {
        if (typeof time !== "number") {
          setHover("");
          return;
        }
        const values = plots.current.flatMap(({ plot }) => {
          const p = seriesData.get(plot);
          return p && "value" in p ? [formatValue(p.value)] : [];
        });
        setHover(
          values.length
            ? utcLabel.format(time * TIME_UNITS.millisecondsPerSecond) +
                " UTC · " +
                values.join(" / ")
            : "",
        );
      });
    return () => {
      chart.remove();
      chartRef.current = null;
      plots.current = [];
      initialized.current = false;
      reference.current = null;
    };
  }, [height, compact, unit]);
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const scale = chart.timeScale();
    const previous = initialized.current ? scale.getVisibleRange() : null;
    const wasLatest = initialized.current && scale.scrollPosition() >= -ONE;
    let replaced = false;
    while (plots.current.length > series.length) {
      const removed = plots.current.pop()!;
      chart.removeSeries(removed.plot);
      if (!plots.current.length) reference.current = null;
    }
    for (const [index, line] of series.entries()) {
      const options = {
        color: line.color,
        lineWidth: chartDisplay.lineWidth,
        lineVisible: !line.markers,
        pointMarkersVisible:
          !!line.markers || line.points.length < chartDisplay.sparsePoints,
        lastValueVisible: false,
        priceLineVisible: false,
        autoscaleInfoProvider: (
          original: () => import("lightweight-charts").AutoscaleInfo | null,
        ) => {
          const info = original();
          if (!info?.priceRange || !equity || detail) return info;
          const { minValue, maxValue } = info.priceRange;
          const base =
            startingEquity ??
            line.points.find((p) => p.value !== null)?.value ??
            minValue;
          return {
            ...info,
            priceRange: equityBounds(minValue, maxValue, base),
          };
        },
      };
      const existing = plots.current[index];
      const plot = existing?.plot ?? chart.addSeries(LineSeries, options);
      plot.applyOptions(options);
      const points: Datum[] = line.points.map((p) =>
        p.value === null
          ? { time: p.ts as UTCTimestamp }
          : { time: p.ts as UTCTimestamp, value: p.value },
      );
      if (existing && appendable(existing.points, points)) {
        for (const point of points.slice(existing.points.length - ONE))
          plot.update(point);
      } else {
        plot.setData(points);
        replaced = true;
      }
      plots.current[index] = { plot, points };
    }
    if (!initialized.current && times.length) {
      if (compact) scale.fitContent();
      else
        resetViewport(
          chart,
          times.length,
          fullWindow
            ? times.length
            : equity
              ? chartDisplay.equityWindow
              : chartDisplay.marketWindow,
        );
      initialized.current = true;
    } else if (replaced && previous) {
      scale.setVisibleRange(previous);
      if (wasLatest) scale.scrollToRealTime();
    }
    const main = plots.current[ZERO]?.plot;
    if (main && reference.current) {
      main.removePriceLine(reference.current);
      reference.current = null;
    }
    if (main && showReference && startingEquity !== undefined)
      reference.current = main.createPriceLine({
        price: startingEquity,
        color: "#546876",
        title: "Start",
        lineStyle: LineStyle.Dashed,
        lineWidth: ONE,
      });
  }, [
    series,
    times,
    equity,
    detail,
    startingEquity,
    showReference,
    compact,
    height,
    unit,
    fullWindow,
  ]);
  const values = series[ZERO]?.points.filter((p) => p.value !== null) ?? [];
  const start = values[ZERO]?.value,
    end = values.at(-ONE)?.value;
  return (
    <div className="financial-chart">
      {!compact && (
        <div className="chart-caption">
          <small>
            {first !== undefined && last !== undefined
              ? `${utcLabel.format(first * TIME_UNITS.millisecondsPerSecond)} – ${utcLabel.format(last * TIME_UNITS.millisecondsPerSecond)} UTC`
              : "No observations available"}
          </small>
          <div className="g-controls">
            {equity && (
              <>
                <select
                  aria-label="Equity time range"
                  value={range}
                  onChange={(e) => {
                    const value = Number(e.target.value);
                    select(value);
                    reset(value);
                  }}
                >
                  <option value={ZERO}>Recent</option>
                  {equityRanges.map(([name, value]) => (
                    <option
                      key={name}
                      value={value}
                      disabled={
                        value !== Infinity &&
                        (last ?? ZERO) - (first ?? ZERO) < value
                      }
                    >
                      {name}
                    </option>
                  ))}
                </select>
                <button
                  aria-pressed={detail}
                  onClick={() => zoomDetail(!detail)}
                >
                  Fine scale
                </button>
                {startingEquity !== undefined && (
                  <button
                    aria-pressed={showReference}
                    onClick={() => toggleReference(!showReference)}
                  >
                    Starting equity
                  </button>
                )}
              </>
            )}
            <button onClick={() => reset()}>Reset view</button>
          </div>
        </div>
      )}
      <div
        ref={host}
        className={compact ? "equity-chart sparkline" : "equity-chart"}
        role="img"
        aria-label={label}
      />
      {!compact && (
        <small className="chart-readout">
          {hover ||
            (values.length < chartDisplay.sparsePoints
              ? "Limited history · observed points only"
              : equity && start && end != null
                ? `${usd.format(end - start)} (${((end / start - ONE) * PERCENT).toFixed(chartDisplay.percentDecimals)}%) across available observations`
                : "\u00a0")}
        </small>
      )}
      {!compact && series.length > ONE && (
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
