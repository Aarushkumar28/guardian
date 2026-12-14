import { useQuery } from "@tanstack/react-query";
import { request } from "../api/client";
import type { BotConfig } from "../api/tradingBot";
import { ComparisonChart } from "../components/ComparisonChart";

type Row = {
  ts: number;
  values: Record<string, number | null>;
  entry: boolean;
  exit: boolean;
};
export function RuleHistory({ config }: { config: BotConfig }) {
  const preview = useQuery({
    queryKey: ["bot", "indicator-preview", config],
    queryFn: ({ signal }) =>
      request<{ rows: Row[] }>(
        "/experience/indicator-preview",
        config,
        "POST",
        signal,
      ),
    staleTime: Infinity,
    retry: false,
  });
  const rows = preview.data?.rows;
  return (
    <section className="indicator-evidence">
      <h3>Indicator history</h3>
      {preview.isError && (
        <p role="alert">Check the rule references, periods and thresholds.</p>
      )}
      {preview.isLoading && <p>Calculating indicators…</p>}
      {rows &&
        (["entry", "exit"] as const).map((side) => {
          const rule = config[side],
            rhs = rule.right;
          const points = rows.map((r) => ({
            ts: r.ts,
            value: r.values[rule.left],
          }));
          const matches = rows.filter((r) => r[side]);
          return (
            <section key={side}>
              <h3>
                {side === "entry" ? "Entry" : "Exit"} · {matches.length}{" "}
                qualifying candles
              </h3>
              <ComparisonChart
                height={150}
                label={
                  rule.left +
                  " " +
                  rule.operator.replaceAll("_", " ") +
                  " " +
                  rhs
                }
                series={[
                  { label: rule.left, color: "#3c679f", points },
                  {
                    label: String(rhs),
                    color: "#7958a0",
                    points: rows.map((r) => ({
                      ts: r.ts,
                      value: typeof rhs === "number" ? rhs : r.values[rhs],
                    })),
                  },
                  {
                    label: "Condition met",
                    color: "#283642",
                    markers: true,
                    points: matches.map((r) => ({
                      ts: r.ts,
                      value: r.values[rule.left],
                    })),
                  },
                ]}
              />
            </section>
          );
        })}
      {rows && (
        <small>
          Last {rows.length} five-minute candles before replay. Markers show
          rule matches independent of position state. Paper fills require an
          eligible order.
        </small>
      )}
    </section>
  );
}
