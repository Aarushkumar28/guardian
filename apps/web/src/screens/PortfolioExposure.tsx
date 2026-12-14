import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { paperApi } from "../api/paper";
import { usePaperRisk } from "../api/usePaperRisk";
import { Failure, Loading, Panel } from "../components/DeskUI";
import { money, percent } from "../format";
import { ZERO } from "../constants";

function HistoricalComparison() {
  const query = useQuery({
    queryKey: ["historical-shocks"],
    queryFn: ({ signal }) => paperApi.historicalShocks(signal),
  });
  if (query.error)
    return <Failure error={query.error} retry={() => void query.refetch()} />;
  if (!query.data) return <Loading />;
  const {
    rows,
    capital,
    trend_better_days,
    trend_worst_pnl,
    options_worst_pnl,
  } = query.data;
  if (!rows.length)
    return <p>Load a complete BTCUSD candle history to compare shock days.</p>;
  return (
    <>
      <p>
        Trend following beat the modeled options seller on {trend_better_days}{" "}
        of {rows.length} shock days. Its worst day was {money(trend_worst_pnl)}{" "}
        versus {money(options_worst_pnl)} for the options seller.
      </p>
      <p className="muted">
        Same historical BTC days and {money(capital)} reference notional. Trend
        direction uses the three prior daily returns. Options prices use prior
        realized volatility as an IV proxy. Fees and funding are excluded.
      </p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>UTC date</th>
              <th>BTC move</th>
              <th>BTC options seller</th>
              <th>BTC trend following</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.date}>
                <th scope="row">{row.date}</th>
                <td>{percent(row.spot_return)}</td>
                <td>{money(row.options_pnl)}</td>
                <td>{money(row.trend_pnl)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function PortfolioExposure() {
  const risk = usePaperRisk();
  const [history, setHistory] = useState(false);
  const book = risk.error ? undefined : risk.data;
  const names = new Map(
    book?.account.positions.map((p) => [
      p.strategy_id === "MANUAL" ? "MANUAL" : p.strategy_instance_id,
      p.name,
    ]),
  );
  const positions = book?.exposures ?? [];
  const byMarket = new Map<string, number>();
  let gross = ZERO;
  for (const position of book?.account.positions ?? []) {
    const amount = Math.abs(position.notional);
    byMarket.set(position.instrument, (byMarket.get(position.instrument) ?? ZERO) + amount);
    gross += amount;
  }
  return (
    <>
      {book?.execution_mode === "live_paper" && (
        <Panel title="Portfolio concentration">
          <p>Combined gross exposure {money(gross)}.</p>
          {book.drawdown != null && <p>Portfolio drawdown {percent(book.drawdown)}.</p>}
          {gross > ZERO && (
            <dl className="market-metrics">
              {[...byMarket].map(([symbol, amount]) => (
                <div key={symbol}><dt>{symbol}</dt><dd>{percent(amount / gross)} of gross exposure</dd></div>
              ))}
            </dl>
          )}
        </Panel>
      )}
      <Panel title="Exposure overlap">
        {positions.length === ZERO ? (
          <p>Open paper positions to see which strategies share risk.</p>
        ) : (
          <>
            <p className="muted">
              Positions determine the overlap. Identical exposure points in the
              same direction. A negative score means the positions offset on
              these factors.
            </p>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Strategy</th>
                    <th>Market</th>
                    <th>Delta notional</th>
                    <th>Gamma per 1% move</th>
                    <th>Vega per IV point</th>
                    <th>Theta per day</th>
                  </tr>
                </thead>
                <tbody>
                  {positions.flatMap((position) =>
                    Object.entries(position.by_underlying)
                      .filter(([, f]) =>
                        [
                          f.dollar_delta,
                          f.dollar_gamma,
                          f.dollar_vega,
                          f.theta,
                        ].some((value) => value !== ZERO),
                      )
                      .map(([asset, f]) => (
                        <tr key={position.strategy_id + asset}>
                          <th scope="row">
                            {names.get(position.strategy_id) ??
                              "Paper position"}
                          </th>
                          <td>{asset}</td>
                          <td>{money(f.dollar_delta)}</td>
                          <td>{money(f.dollar_gamma)}</td>
                          <td>{money(f.dollar_vega)}</td>
                          <td>{money(f.theta)}</td>
                        </tr>
                      )),
                  )}
                </tbody>
              </table>
            </div>
            {book?.overlap?.length ? (
              <ul>
                {book.overlap.map((pair) => (
                  <li key={pair.left + pair.right}>
                    {names.get(pair.left)} and {names.get(pair.right)} ·{" "}
                    {percent(pair.overlap)} signed overlap
                    {pair.short_volatility
                      ? " · Both lose when volatility rises."
                      : ""}
                  </li>
                ))}
              </ul>
            ) : (
              <p>Open positions from a second strategy to compare overlap.</p>
            )}
          </>
        )}
      </Panel>
      <Panel title="Historical shock comparison">
        <button aria-expanded={history} onClick={() => setHistory(!history)}>
          {history ? "Hide shock days" : "Compare on historical shock days"}
        </button>
        {history && <HistoricalComparison />}
      </Panel>
    </>
  );
}
