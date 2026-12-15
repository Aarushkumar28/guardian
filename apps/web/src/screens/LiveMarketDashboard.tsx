import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { paperApi, PAPER_QUERY, PAPER_UI } from "../api/paper";
import { ComparisonChart } from "../components/ComparisonChart";
import { ActionError } from "../components/DeskUI";
import { CHART, TIME_UNITS, ZERO } from "../constants";
import { number, utc } from "../format";
import { PaperTrade } from "./PaperTrade";

export function LiveMarketDashboard({ kill, openStrategies }: { kill: boolean; openStrategies: () => void }) {
  const queries = useQueryClient();
  const [selected, setSelected] = useState("BTCUSD");
  const market = useQuery({
    queryKey: [...PAPER_QUERY, "live-market"],
    queryFn: ({ signal }) => paperApi.liveMarket(signal),
    refetchInterval: PAPER_UI.riskPollMs,
  });
  const connect = useMutation({
    mutationFn: paperApi.startLive,
    onSuccess: () => queries.invalidateQueries({ queryKey: PAPER_QUERY }),
  });
  const data = market.data;
  const candles = data?.series[selected];
  const chartSeries = useMemo(
    () => [{ label: selected, color: "#3f9bbc", points: candles ?? [] }],
    [selected, candles],
  );
  const handleRetry = () => void market.refetch();
  return (
    <>
      <section className="panel live-market-panel">
        <div className="live-market-toolbar">
          <h3>Delta India perpetuals</h3>
          <span className="live-market-tag">5-minute closes · USD</span>
        </div>
        {market.isError && (
          <button onClick={handleRetry}>Retry market connection</button>
        )}
        {data && !data.session_id && (
          <button className="primary" disabled={!data.enabled || kill || connect.isPending}
            onClick={() => connect.mutate()}>
            {connect.isPending ? "Connecting…" : "Connect live paper market"}
          </button>
        )}
        {data?.session_id && (
          <p role="status">
            {data.state === "connected" ? "Connected" : "Waiting for synchronized candles"}
            {data.as_of != null && (
              <> · Last close {utc(new Date(data.as_of * TIME_UNITS.millisecondsPerSecond).toISOString())}</>
            )}
          </p>
        )}
        <ActionError error={connect.error} />
        <div className="live-asset-grid">
          {Object.keys(data?.series ?? {}).map((symbol) => (
            <button key={symbol} aria-pressed={selected === symbol} onClick={() => setSelected(symbol)}>
              <span className="live-asset-symbol">
                {symbol}
                {(symbol === "SOLUSD" || symbol === "XRPUSD") && <small>Chart only</small>}
              </span>
              <strong className="live-asset-price">
                {data?.prices[symbol] === undefined ? "Waiting for price" : `$${number(data.prices[symbol])}`}
              </strong>
            </button>
          ))}
        </div>
        {candles && candles.length > ZERO && (
          <div className="live-chart" key={selected}><ComparisonChart height={CHART.marketHeight} label={`${selected} finalized live closes`}
            series={chartSeries} /></div>
        )}
      </section>
      {data?.session_id && (
        <details className="panel"><summary>Manual paper trade</summary>
          <PaperTrade kill={kill} openStrategies={openStrategies} />
        </details>
      )}
    </>
  );
}
