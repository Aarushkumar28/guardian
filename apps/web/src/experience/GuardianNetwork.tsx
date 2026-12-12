import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ExposureFlow } from "./ExposureFlow";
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
  const [map, setMap] = useState("Exposure flow");
  const [method, setMethod] = useState("pearson");
  const [minutes, setMinutes] = useState(60);
  const [days, setDays] = useState(7);
  const [window, setWindow] = useState(30);
  const [node, setNode] = useState<string>();
  const [pair, setPair] = useState<Relationship>();
  const active = book.instances.filter((s) =>
    ["running", "paused", "stopping"].includes(s.status),
  );
  const ids = active.map((s) => s.strategy_instance_id);
  const historical = useQuery({
    queryKey: ["guardian", "history", method, minutes, days, ids],
    queryFn: () =>
      experience.relationships(method, 30, undefined, undefined, minutes, days),
    enabled: ids.length > 1 && (advanced || map !== "Exposure flow"),
    staleTime: Infinity,
  });
  const selected =
    pair && ids.includes(pair.left) && ids.includes(pair.right)
      ? pair
      : !advanced && map === "Relationships" && ids.length === 2
        ? historical.data?.pairs[0]
        : undefined;
  const details = useQuery({
    queryKey: [
      "guardian",
      "pair",
      method,
      window,
      selected?.left,
      selected?.right,
      minutes,
      days,
    ],
    queryFn: () =>
      experience.relationships(
        method,
        window,
        selected?.left,
        selected?.right,
        minutes,
        days,
      ),
    enabled: !!selected,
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
  ].sort((a, b) => a.id.localeCompare(b.id));
  const edges = historical.data?.pairs ?? [];
  const edgeMap = new Map(edges.map((p) => [pairKey(p.left, p.right), p]));
  const coordinates = new Map(
    nodes.map((n, i) => [
      n.id,
      {
        x:
          nodes.length === 2
            ? 24 + i * 52
            : 50 +
              39 * Math.cos((i * 2 * Math.PI) / nodes.length - Math.PI / 2),
        y:
          nodes.length === 2
            ? 50
            : 50 +
              29 * Math.sin((i * 2 * Math.PI) / nodes.length - Math.PI / 2),
      },
    ]),
  );
  const capital = Math.max(1, ...nodes.map((n) => n.capital));
  const item = active.find((s) => s.strategy_instance_id === node);
  const detail = details.data?.pairs[0];
  const joint = new Set(
    detail?.returns?.filter(([, a, b]) => a < 0 && b < 0).map(([ts]) => ts),
  );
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
          <h2>{advanced ? "Return statistics" : "Portfolio risk map"}</h2>
          {!advanced && (
            <div className="g-controls">
              {["Exposure flow", "Relationships", "Heatmap"].map((v) => (
                <button
                  key={v}
                  aria-pressed={v === map}
                  onClick={() => {
                    setMap(v);
                    setNode(undefined);
                    setPair(undefined);
                  }}
                >
                  {v}
                </button>
              ))}
            </div>
          )}
        </div>
        {!advanced && map === "Exposure flow" && <ExposureFlow book={book} />}
        {advanced && (
          <div className="g-controls">
            <label>
              Return frequency{" "}
              <select
                value={minutes}
                onChange={(e) => setMinutes(Number(e.target.value))}
              >
                {[5, 15, 60].map((n) => (
                  <option key={n} value={n}>
                    {n} min
                  </option>
                ))}
              </select>
            </label>
            <label>
              Comparison period{" "}
              <select
                value={days}
                onChange={(e) => setDays(Number(e.target.value))}
              >
                {[1, 3, 7].map((n) => (
                  <option key={n} value={n}>
                    {n} days
                  </option>
                ))}
              </select>
            </label>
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
        {(advanced || map !== "Exposure flow") && (
          <small>
            Simulated strategy returns over {days} recorded days. Minimum 30
            paired returns.
          </small>
        )}
        {!advanced &&
          map === "Relationships" &&
          nodes.length >= 3 &&
          nodes.length <= 6 && (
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
                      {e.value?.toFixed(2) ?? "—"} · n={e.count}
                    </button>
                  )
                );
              })}
            </div>
          )}
        {!nodes.length && <p>Activate a strategy to see it here.</p>}
        {map !== "Exposure flow" && nodes.length === 1 && (
          <p>A second strategy adds a relationship to compare.</p>
        )}
        {!advanced &&
          map === "Relationships" &&
          nodes.length >= 3 &&
          nodes.length <= 6 && (
            <small>
              Node size shows allocated or reserved capital. Line thickness
              shows relationship strength.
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
      {(advanced ||
        map === "Heatmap" ||
        (map === "Relationships" && nodes.length > 6)) &&
        nodes.length > 1 && (
          <section className="g-panel">
            <h2>Correlation heatmap</h2>
            <div className="heat-key">
              −1 Opposite <i /> +1 Together
            </div>
            <div className="g-table heat-matrix">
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
                                className="g-cell"
                                title={
                                  edge.value === null
                                    ? "Insufficient or constant returns"
                                    : edge.count + " paired returns"
                                }
                                style={{
                                  background:
                                    edge.value === null
                                      ? "#f2f2f2"
                                      : `color-mix(in srgb, ${edge.value < 0 ? "#af82cc" : "#609ce4"} ${Math.abs(edge.value) * 85 + 10}%, white)`,
                                }}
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
      {!advanced && map === "Relationships" && nodes.length === 1 && (
        <StrategyCard id={nodes[0].id} book={book} />
      )}
      {advanced && (
        <details className="g-panel">
          <summary>Current exposure similarity matrix</summary>
          <div className="g-table">
            <table>
              <thead>
                <tr>
                  <th>Strategy</th>
                  {nodes.map((n) => (
                    <th key={n.id}>{book.names[n.id]}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {nodes.map((a) => (
                  <tr key={a.id}>
                    <th>{book.names[a.id]}</th>
                    {nodes.map((b) => (
                      <td key={b.id}>
                        {current.get(pairKey(a.id, b.id))?.toFixed(2) ?? "—"}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      {selected && (
        <section className="g-panel">
          <h2>
            {book.names[selected.left]} × {book.names[selected.right]}
          </h2>
          <div className="g-two">
            <StrategyCard id={selected.left} book={book} />
            <StrategyCard id={selected.right} book={book} />
          </div>
          <p>
            Current overlap{" "}
            {current.has(pairKey(selected.left, selected.right))
              ? pct(current.get(pairKey(selected.left, selected.right))!)
              : "unavailable without both positions"}
          </p>
          {current.has(pairKey(selected.left, selected.right)) && (
            <small>
              Similar directions can add exposure to the same market move.
              Opposing directions can offset signed exposure while both
              positions remain open.
            </small>
          )}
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
                {detail.count} paired {minutes}-minute returns{" "}
                {detail.value != null &&
                  `· ${details.data.method} ${detail.value.toFixed(2)}`}
              </small>
              {detail.value != null && (
                <div
                  className="v4-scale"
                  aria-label="Historical correlation from minus one to plus one"
                >
                  <span>−1</span>
                  <div>
                    <i style={{ left: pct((detail.value + 1) / 2) }} />
                  </div>
                  <span>+1</span>
                </div>
              )}
              <p>
                Joint negative returns{" "}
                {detail.count
                  ? pct((detail.joint_losses ?? 0) / detail.count)
                  : "—"}{" "}
                ({detail.joint_losses ?? 0}/{detail.count}) · Downside
                correlation{" "}
                {detail.downside?.value?.toFixed(2) ?? "unavailable"} · n=
                {detail.downside?.count ?? 0}
              </p>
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
                    ...(detail.returns?.some(([, a, b]) => a < 0 && b < 0)
                      ? [
                          {
                            label: "Joint loss intervals",
                            color: "#bd576e",
                            points: detail.equity.map((m) => ({
                              ts: m.ts,
                              value: joint.has(m.ts) ? m.left : null,
                            })),
                            markers: true,
                          },
                        ]
                      : []),
                  ]}
                />
              )}
              <ReturnScatter points={detail.returns ?? []} />
              {!!detail.rolling?.some(([, v]) => v !== null) && (
                <ComparisonChart
                  label="Rolling historical strategy correlation"
                  series={[
                    {
                      label: `${window} intervals`,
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

function StrategyCard({ id, book }: { id: string; book: GuardianSnapshot }) {
  const strategy = book.instances.find((s) => s.strategy_instance_id === id);
  const positions = book.account.positions.filter(
    (p) => p.strategy_instance_id === id,
  );
  return (
    <article className="v4-strategy">
      <small>
        {strategy?.source_type === "MARKETPLACE"
          ? "Marketplace strategy"
          : "Custom bot"}
      </small>
      <h3>{book.names[id] ?? id}</h3>
      <p>{cash(strategy?.allocated_capital ?? 0)} allocated</p>
      <p>
        {positions.length
          ? positions
              .map(
                (p) =>
                  p.instrument +
                  " " +
                  (p.notional > 0 ? "long" : "short") +
                  " · " +
                  cash(Math.abs(p.notional)),
              )
              .join(" / ")
          : "Flat"}
      </p>
      <small>
        {book.report
          ? cash(book.report.contributions[id] ?? 0) +
            " contribution to expected shortfall"
          : "Risk estimate unavailable"}
      </small>
    </article>
  );
}
function ReturnScatter({ points }: { points: [number, number, number][] }) {
  const max = Math.max(
    0.0001,
    ...points.map(([, a, b]) => Math.max(Math.abs(a), Math.abs(b))),
  );
  if (!points.length) return null;
  return (
    <details>
      <summary>Aligned return scatter</summary>
      <svg
        className="v4-scatter"
        viewBox="0 0 320 190"
        role="img"
        aria-label="Aligned returns. Left strategy on horizontal axis, right strategy on vertical axis. Joint losses are red."
      >
        <path d="M10 95H310M160 10V180" stroke="#a5b2c4" />
        {points.map(([ts, a, b]) => (
          <circle
            key={ts}
            cx={160 + (a / max) * 144}
            cy={95 - (b / max) * 80}
            r="2.8"
            fill={a < 0 && b < 0 ? "#b64964" : "#477fbc"}
            opacity=".65"
          >
            <title>
              {date(ts)} · {pct(a)} / {pct(b)}
            </title>
          </circle>
        ))}
      </svg>
      <small>
        Axes are centered at zero and run from −{pct(max)} to +{pct(max)}.
      </small>
    </details>
  );
}
