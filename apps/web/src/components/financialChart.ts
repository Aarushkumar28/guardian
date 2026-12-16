import { ColorType, type IChartApi, type Time } from "lightweight-charts";
import { CHART_COLORS } from "../constants";

export const chartStyle = {
  autoSize: true,
  layout: {
    background: { type: ColorType.Solid, color: CHART_COLORS.background },
    textColor: CHART_COLORS.text,
    fontSize: 11,
  },
  grid: {
    vertLines: { color: CHART_COLORS.grid },
    horzLines: { color: CHART_COLORS.grid },
  },
  timeScale: {
    timeVisible: true,
    secondsVisible: false,
    borderColor: CHART_COLORS.border,
    shiftVisibleRangeOnNewBar: true,
  },
  rightPriceScale: {
    borderColor: CHART_COLORS.border,
    scaleMargins: { top: 0.15, bottom: 0.15 },
  },
};

export const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
export const utcLabel = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

export function defaultViewport(count: number, limit = 96) {
  return { from: count - Math.max(24, Math.min(count, limit)), to: count + 2 };
}

export function resetViewport(chart: IChartApi, count: number, limit?: number) {
  if (count)
    chart.timeScale().setVisibleLogicalRange(defaultViewport(count, limit));
}

export function equityBounds(min: number, max: number, capital: number) {
  const center = (min + max) / 2;
  const half = Math.max((max - min) / 2, Math.abs(capital) * 0.0025, 1);
  return { minValue: center - half, maxValue: center + half };
}

export function appendable<T extends { time: Time }>(old: T[], next: T[]) {
  if (!old.length || next.length < old.length) return false;
  for (let index = 0; index < old.length; index++) {
    if (old[index].time !== next[index].time) return false;
    if (
      index < old.length - 1 &&
      JSON.stringify(old[index]) !== JSON.stringify(next[index])
    )
      return false;
  }
  return true;
}

export const chartDisplay = {
  sparsePoints: 4,
  equityWindow: 288,
  marketWindow: 96,
  digits: 4,
  lineWidth: 2,
  percentDecimals: 2,
  axisPercentDecimals: 1,
} as const;
export const equityRanges = [
  ["1H", 3600],
  ["6H", 21600],
  ["24H", 86400],
  ["7D", 604800],
  ["30D", 2592000],
  ["All", Infinity],
] as const;
