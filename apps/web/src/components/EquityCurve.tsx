import { useMemo } from "react";
import type { EquityPoint } from "../api/marketplace";
import { CHART_COLORS, ZERO } from "../constants";
import { ComparisonChart } from "./ComparisonChart";

export function EquityCurve({
  points,
  compact = false,
}: {
  points: EquityPoint[];
  compact?: boolean;
}) {
  const series = useMemo(
    () => [
      {
        label: "Equity",
        color: CHART_COLORS.primary,
        points: points.map((p) => ({ ts: p.ts, value: p.equity })),
      },
    ],
    [points],
  );
  return (
    <>
      <ComparisonChart
        label="Simulated equity curve in USD"
        unit="equity"
        compact={compact}
        startingEquity={points[ZERO]?.equity}
        series={series}
      />
      {!compact && (
        <a href="/chart-license.txt" className="muted">
          Lightweight Charts™ license and attribution
        </a>
      )}
    </>
  );
}
