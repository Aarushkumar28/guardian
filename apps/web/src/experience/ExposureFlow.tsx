import { identity, definition } from "./strategyIdentity";
import { useEffect, useState } from "react";
import { cash, pct, type GuardianSnapshot } from "./api";

import { exposureGroups } from "./exposureGroups";
export function ExposureFlow({ book }: { book: GuardianSnapshot }) {
  const keys = book.account.positions
    .filter((p) => p.notional !== 0)
    .map((p) => p.strategy_instance_id + ":" + Math.sign(p.notional))
    .sort()
    .join("|");
  const [previous, setPrevious] = useState({ keys, book });
  const [closing, setClosing] = useState<GuardianSnapshot>();
  if (previous.book !== book) {
    if (previous.keys.split("|").some((k) => k && !keys.split("|").includes(k)))
      setClosing(previous.book);
    setPrevious({ keys, book });
  }
  useEffect(() => {
    if (!closing) return;
    const timeout = window.setTimeout(() => setClosing(undefined), 240);
    return () => window.clearTimeout(timeout);
  }, [closing]);
  return (
    <div className="flow-stage">
      <FlowDiagram book={book} />
      {closing && (
        <div className="flow-exit" aria-hidden="true" inert>
          <FlowDiagram book={closing} />
        </div>
      )}
    </div>
  );
}
function FlowDiagram({ book }: { book: GuardianSnapshot }) {
  const [focus, setFocus] = useState("");
  const groups = exposureGroups(book.account.positions);
  const rows = groups.flatMap(([, ps]) => ps);
  if (!rows.length)
    return (
      <div className="flow-empty">
        {book.instances.length
          ? "Strategies are active. Their first open positions will appear here after eligible fills."
          : "Activate a strategy or place a paper trade to see directional exposure."}
      </div>
    );
  const total = rows.reduce((v, p) => v + Math.abs(p.notional), 0);
  const scale = Math.max(total, book.account.equity * 0.05);
  const height = Math.max(200, rows.length * 64);
  const selected =
    rows.some((p) => p.strategy_instance_id === focus) ||
    groups.some(([id]) => id === focus)
      ? focus
      : "";
  const toggle = (id: string) => setFocus(selected === id ? "" : id);
  let index = 0;
  return (
    <div className="risk-flow">
      <div className="flow-caption">
        <span>Strategy position</span>
        <span>Directional exposure</span>
      </div>
      <div className="flow-scroll">
        <svg
          viewBox={`0 0 800 ${height}`}
          role="group"
          aria-label="Marked positions by strategy and direction"
        >
          {groups.map(([key, positions]) => {
            const subtotal = positions.reduce(
              (v, p) => v + Math.abs(p.notional),
              0,
            );
            const mid = ((index + positions.length / 2) * height) / rows.length;
            let offset = mid - ((subtotal / scale) * 44) / 2;
            const interactive = (id: string) => ({
              tabIndex: 0,
              role: "button",
              "aria-pressed": selected === id,
              onClick: () => toggle(id),
              onKeyDown: (e: React.KeyboardEvent) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  toggle(id);
                }
              },
            });
            return (
              <g key={key}>
                {positions.map((p) => {
                  const id = p.strategy_instance_id;
                  const y = ((index++ + 0.5) * height) / rows.length;
                  const width = (Math.abs(p.notional) / scale) * 44;
                  const end = offset + width / 2;
                  offset += width;
                  const label =
                    p.name +
                    " · " +
                    p.contracts +
                    " contracts · " +
                    cash(p.notional);
                  return (
                    <g
                      key={id}
                      opacity={
                        !selected || selected === id || selected === key
                          ? 1
                          : 0.2
                      }
                      {...interactive(id)}
                      aria-label={label}
                    >
                      <title>{label}</title>
                      <path
                        d={`M255 ${y} C405 ${y},415 ${end},560 ${end}`}
                        fill="none"
                        stroke={positions.length > 1 ? "#cf9749" : "#6399cb"}
                        strokeWidth={width}
                      />
                      <rect
                        x="8"
                        y={y - 23}
                        width="248"
                        height="46"
                        rx="12"
                        fill="#eef3f7"
                        stroke={identity(definition(book.instances, id)).color}
                      />
                      <text x="22" y={y - 2}>
                        {identity(definition(book.instances, id)).symbol}{" "}
                        {p.name.length > 28
                          ? p.name.slice(0, 27) + "…"
                          : p.name}
                      </text>
                      <text className="flow-value" x="22" y={y + 15}>
                        {cash(p.notional)}
                      </text>
                    </g>
                  );
                })}
                <g
                  {...interactive(key)}
                  aria-label={key + " " + cash(subtotal)}
                >
                  <title>{positions.map((p) => p.name).join(", ")}</title>
                  <rect
                    x="558"
                    y={mid - 29}
                    width="234"
                    height="58"
                    rx="15"
                    fill={positions.length > 1 ? "#fff1da" : "#e3edf8"}
                  />
                  <text x="574" y={mid - 4}>
                    {key} · {cash(subtotal)}
                  </text>
                  <text className="flow-value" x="574" y={mid + 16}>
                    {book.account.equity > 0
                      ? pct(subtotal / book.account.equity) + " of equity"
                      : "Equity share unavailable"}{" "}
                    · {positions.length} sources
                  </text>
                </g>
              </g>
            );
          })}
        </svg>
      </div>
      <small>
        Width shows marked dollars. Select a position or exposure to isolate its
        connections.
      </small>
    </div>
  );
}
