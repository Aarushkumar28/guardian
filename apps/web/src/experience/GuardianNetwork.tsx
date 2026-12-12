import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ComparisonChart } from "../components/ComparisonChart";
import { paperApi } from "../api/paper";
import { ActionError } from "../components/DeskUI";
import {
  cash,
  experience,
  pct,
  type GuardianSnapshot,
  type Relationship,
} from "./api";

const pairKey = (left: string, right: string) => [left, right].sort().join(":");
const date = (ts: number) => new Date(ts * 1000).toISOString().slice(0, 10);
function tone(value: number | null) {
  if (value === null) return "missing";
  if (value < -0.15) return "negative";
  if (value >= 0.7) return "strong";
  if (value >= 0.35) return "moderate";
  return "weak";
}

export function GuardianNetwork({
  book,
  advanced = false,
}: {
  book: GuardianSnapshot;
  advanced?: boolean;
}) {
  const [exposure, setExposure] = useState(false);
  const [method, setMethod] = useState("pearson");
  const [window, setWindow] = useState(30);
  const [node, setNode] = useState<string>();
  const [pair, setPair] = useState<Relationship>();
  const active = book.instances.filter((s) =>
    ["running", "paused", "stopping"].includes(s.status),
  );
  const ids = active.map((s) => s.strategy_instance_id);
  const historical = useQuery({
    queryKey: ["guardian", "history", method, ids],
    queryFn: () => experience.relationships(method),
    enabled: ids.length > 1,
    staleTime: Infinity,
  });
  const details = useQuery({
    queryKey: ["guardian", "pair", method, window, pair?.left, pair?.right],
    queryFn: () =>
      experience.relationships(method, window, pair?.left, pair?.right),
    enabled: !!pair && ids.includes(pair.left) && ids.includes(pair.right),
    staleTime: Infinity,
  });
  const current = new Map(
    book.overlap?.map((p) => [pairKey(p.left, p.right), p.overlap]),
  );
  const nodes = [
    ...active.map((s) => ({
      id: s.strategy_instance_id,
      capital: s.allocated_capital,
    })),
    ...(exposure &&
    book.account.positions.some((p) => p.strategy_id === "MANUAL")
      ? [{ id: "MANUAL", capital: book.account.manual_reserved ?? 0 }]
      : []),
  ];
  const edges: Relationship[] = exposure
    ? nodes.flatMap((a, i) =>
        nodes.slice(i + 1).map((b) => ({
          left: a.id,
          right: b.id,
          value: current.get(pairKey(a.id, b.id)) ?? null,
          count: 0,
          reason: null,
        })),
      )
    : (historical.data?.pairs ?? []);
  const edgeMap = new Map(edges.map((p) => [pairKey(p.left, p.right), p]));
  const coordinates = new Map(
    nodes.map((n, i) => [
      n.id,
      {
        x: 50 + 39 * Math.cos((i * 2 * Math.PI) / nodes.length - Math.PI / 2),
        y: 50 + 29 * Math.sin((i * 2 * Math.PI) / nodes.length - Math.PI / 2),
      },
    ]),
  );
  const capital = Math.max(1, ...nodes.map((n) => n.capital));
  const item = active.find((s) => s.strategy_instance_id === node);
  const detail = details.data?.pairs[0];
  const ledger = useQuery({
    queryKey: ["guardian", "strategy-ledger", item?.id, item?.latest?.ts],
    queryFn: () => paperApi.detail(item!.id),
    enabled: !!item,
  });
  const nodePositions = book.account.positions.filter(
    (p) =>
      (p.strategy_id === "MANUAL" ? "MANUAL" : p.strategy_instance_id) === node,
  );
  function choosePair(edge: Relationship) {
    setPair(edge);
    setNode(undefined);
  }
  return (
    <div className="guardian-stack">
      <section className="g-panel">
        <div className="g-heading">
          <h2>
            {advanced
              ? "Historical backtest analytics"
              : "Strategy relationships"}
          </h2>
          {!advanced && (
            <div className="g-controls">
              <button
                aria-pressed={!exposure}
                onClick={() => {
                  setExposure(false);
                  setPair(undefined);
                }}
              >
                Historical returns
              </button>
              <button
                aria-pressed={exposure}
                onClick={() => {
                  setExposure(true);
                  setPair(undefined);
                }}
              >
                Current collisions
              </button>
            </div>
          )}
        </div>
        {advanced && (
          <div className="g-controls">
            <label>
              Historical method
              <select
                value={method}
                onChange={(e) => setMethod(e.target.value)}
              >
                <option value="pearson">Pearson</option>
                <option value="spearman">Spearman</option>
              </select>
            </label>
            <label>
              Rolling window
              <select
                value={window}
                onChange={(e) => setWindow(Number(e.target.value))}
              >
                {[30, 48, 72, 120].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
          </div>
        )}
        <small>
          {exposure
            ? "Directional overlap from marked positions. Grey means no pair of open positions."
            : "Simulated strategy returns on the seven recorded days before the demo. Minimum 30 paired hourly returns."}
        </small>
        {!advanced && nodes.length > 0 && (
          <div className="g-network">
            <svg
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              {edges.map((e) => {
                const a = coordinates.get(e.left),
                  b = coordinates.get(e.right);
                return (
                  a &&
                  b && (
                    <line
                      key={pairKey(e.left, e.right)}
                      x1={a.x}
                      y1={a.y}
                      x2={b.x}
                      y2={b.y}
                      className={tone(e.value)}
                      strokeWidth={1 + Math.abs(e.value ?? 0) * 5}
                      vectorEffect="non-scaling-stroke"
                    />
                  )
                );
              })}
            </svg>
            {nodes.map((n) => {
              const point = coordinates.get(n.id)!;
              return (
                <button
                  key={n.id}
                  aria-pressed={node === n.id}
                  className="g-node"
                  style={{
                    left: `${point.x}%`,
                    top: `${point.y}%`,
                    width: `${55 + 47 * Math.sqrt(n.capital / capital)}px`,
                  }}
                  onClick={() => {
                    setNode(n.id);
                    setPair(undefined);
                  }}
                >
                  {book.names[n.id]}
                </button>
              );
            })}
            {edges.map((e) => {
              const a = coordinates.get(e.left),
                b = coordinates.get(e.right);
              return (
                a &&
                b && (
                  <button
                    key={pairKey(e.left, e.right)}
                    className={`g-edge ${tone(e.value)}`}
                    aria-label={`Inspect ${book.names[e.left]} and ${book.names[e.right]}`}
                    style={{
                      left: `${(a.x + b.x) / 2}%`,
                      top: `${(a.y + b.y) / 2}%`,
                    }}
                    onClick={() => choosePair(e)}
                  >
                    {e.value?.toFixed(2) ?? "—"}
                  </button>
                )
              );
            })}
          </div>
        )}
        {!nodes.length && <p>Activate a strategy to see it here.</p>}
        {nodes.length === 1 && (
          <p>A second strategy adds a relationship to compare.</p>
        )}
        {!advanced && nodes.length > 0 && (
          <small>
            Node size shows allocated or reserved capital. Line thickness shows
            relationship strength.
          </small>
        )}
        {node && (item || node === "MANUAL") && (
          <div className="g-detail">
            <h3>{book.names[node]}</h3>
            <p>
              {cash(
                item?.allocated_capital ?? book.account.manual_reserved ?? 0,
              )}{" "}
              allocated · {cash(book.report?.contributions[node] ?? 0)}{" "}
              tail-loss contribution
            </p>
            {item?.latest && (
              <p>
                {cash(item.latest.realized_pnl)} realized ·{" "}
                {cash(item.latest.unrealized_pnl)} unrealized P&L
              </p>
            )}
            {nodePositions.length ? (
              nodePositions.map((p) => (
                <p key={p.instrument}>
                  {p.contracts} {p.instrument} contracts · {cash(p.notional)}{" "}
                  marked exposure
                </p>
              ))
            ) : (
              <p>Flat</p>
            )}
            {item && (
              <details>
                <summary>Configuration & recent fills</summary>
                <p>
                  {item.source_type === "MARKETPLACE"
                    ? "Marketplace strategy"
                    : "Custom bot"}{" "}
                  · {item.status}
                </p>
                {Object.entries(item.config).map(([key, val]) => (
                  <p key={key}>
                    {key.replaceAll("_", " ")} · {val}
                  </p>
                ))}
                {ledger.data?.fills
                  .slice(-5)
                  .reverse()
                  .map((f) => (
                    <p key={f.order_id}>
                      {date(f.ts)} · {f.side} {f.contracts} at {cash(f.price)} ·
                      fee {cash(f.fee)}
                    </p>
                  ))}
                {ledger.data?.fills.length === 0 && <p>No paper fills yet.</p>}
                <ActionError error={ledger.error} />
              </details>
            )}
          </div>
        )}
        <ActionError error={historical.error} />
      </section>
      {nodes.length > 1 && (
        <section className="g-panel">
          <h2>
            {exposure ? "Exposure overlap matrix" : "Strategy return heatmap"}
          </h2>
          <div className="g-table">
            <table>
              <thead>
                <tr>
                  <th scope="col">Strategy</th>
                  {nodes.map((n) => (
                    <th scope="col" key={n.id}>
                      {book.names[n.id]}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {nodes.map((a) => (
                  <tr key={a.id}>
                    <th scope="row">{book.names[a.id]}</th>
                    {nodes.map((b) => {
                      const edge = edgeMap.get(pairKey(a.id, b.id));
                      return (
                        <td key={b.id}>
                          {edge ? (
                            <button
                              className={`g-cell ${tone(edge.value)}`}
                              aria-label={`Compare ${book.names[a.id]} and ${book.names[b.id]}`}
                              onClick={() => choosePair(edge)}
                            >
                              {edge.value?.toFixed(2) ?? "—"}
                            </button>
                          ) : (
                            "—"
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {pair && (
        <section className="g-panel">
          <h2>
            {book.names[pair.left]} × {book.names[pair.right]}
          </h2>
          <p>
            Current overlap{" "}
            {current.has(pairKey(pair.left, pair.right))
              ? pct(current.get(pairKey(pair.left, pair.right))!)
              : "unavailable without both positions"}
          </p>
          {detail && details.data && (
            <>
              <p>
                {detail.value == null
                  ? detail.reason === "constant"
                    ? "One return series is constant."
                    : "Insufficient paired observations."
                  : detail.value >= 0.7
                    ? "These strategies historically moved together."
                    : detail.value < -0.15
                      ? "These strategies historically moved in opposite directions."
                      : "The backtests show a limited or moderate shared return pattern."}
              </p>
              <small>
                {date(details.data.start)} to {date(details.data.end)} UTC ·{" "}
                {detail.count} paired hourly returns{" "}
                {detail.value != null &&
                  `· ${details.data.method} ${detail.value.toFixed(2)}`}
              </small>
              {!!detail.equity?.length && (
                <ComparisonChart
                  label="Aligned historical strategy equity, rebased"
                  series={[
                    {
                      label: book.names[detail.left],
                      color: "#376cbd",
                      points: detail.equity.map((m) => ({
                        ts: m.ts,
                        value: m.left,
                      })),
                    },
                    {
                      label: book.names[detail.right],
                      color: "#008774",
                      points: detail.equity.map((m) => ({
                        ts: m.ts,
                        value: m.right,
                      })),
                    },
                  ]}
                />
              )}
              {!!detail.rolling?.some(([, v]) => v !== null) && (
                <ComparisonChart
                  label="Rolling historical strategy correlation"
                  series={[
                    {
                      label: `${window} hourly returns`,
                      color: "#376cbd",
                      points: detail.rolling.map(([ts, value]) => ({
                        ts,
                        value,
                      })),
                    },
                  ]}
                />
              )}
            </>
          )}
          <ActionError error={details.error} />
        </section>
      )}
    </div>
  );
}
