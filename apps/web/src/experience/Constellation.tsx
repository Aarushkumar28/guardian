import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import type { PaperInstance } from "../api/paper";
import {
  assetName,
  experience,
  type GuardianSnapshot,
  type Relationship,
  type Relationships,
} from "./api";
import { exposureGroups } from "./exposureGroups";
import "./constellation.css";

type Props = {
  book: GuardianSnapshot;
  strategies: PaperInstance[];
  history?: Relationships;
  error: boolean;
  node?: string;
  selected?: Relationship;
  inspector: ReactNode;
  chooseNode: (id: string) => void;
  choosePair: (pair: Relationship) => void;
};
const colors: Record<string, string> = {
  BTC: "#cae0ff",
  ETH: "#dcd2f4",
  SOL: "#a9dfd3",
  XRP: "#d1dae0",
};
function point(index: number, count: number) {
  if (count === 1) return { x: 300, y: 141 };
  if (count === 2) return { x: 130 + 340 * index, y: 130 };
  const angle = (2 * Math.PI * index) / count - Math.PI / 2;
  return { x: 300 + 218 * Math.cos(angle), y: 190 + 141 * Math.sin(angle) };
}
function relation(value: number | null) {
  if (value === null) return "Insufficient data";
  if (value === 0) return "No measured correlation";
  const magnitude = Math.abs(value);
  return (
    (magnitude >= 0.7 ? "Strong" : magnitude >= 0.35 ? "Moderate" : "Weak") +
    (value < 0 ? " negative" : " positive")
  );
}
export function Constellation({
  book,
  strategies,
  history,
  error,
  node,
  selected,
  inspector,
  chooseNode,
  choosePair,
}: Props) {
  const [hover, setHover] = useState<string>();
  const [filter, setFilter] = useState("All assets");
  const [zoom, setZoom] = useState(1);
  const [focus, setFocus] = useState("");
  const [scaled, setScaled] = useState(false);
  const catalog = useQuery({
    queryKey: ["experience", "catalog"],
    queryFn: experience.catalog,
    staleTime: Infinity,
  });
  const sorted = [...strategies].sort((a, b) =>
    a.strategy_instance_id.localeCompare(b.strategy_instance_id),
  );
  const names = book.names;
  const assets = [
    ...new Set(sorted.map((s) => assetName(s.instrument))),
  ].sort();
  const large = sorted.length > 6;
  const group = sorted.filter(
    (s) =>
      !large || !assets.includes(filter) || assetName(s.instrument) === filter,
  );
  const visible = large
    ? [...group].sort(
        (a, b) =>
          a.instrument.localeCompare(b.instrument) ||
          a.strategy_instance_id.localeCompare(b.strategy_instance_id),
      )
    : group;
  const focal =
    visible.find((s) => s.strategy_instance_id === focus)
      ?.strategy_instance_id ?? visible[0]?.strategy_instance_id;
  const coords = new Map(
    visible.map((s, i) => [
      s.strategy_instance_id,
      large
        ? { x: 130 + 340 * (i % 2), y: 65 + 124 * Math.floor(i / 2) }
        : point(i, visible.length),
    ]),
  );
  const height = large
    ? Math.ceil(visible.length / 2) * 124 + 30
    : visible.length <= 2
      ? 245
      : 412;
  const pairs =
    history?.pairs.filter(
      (p) =>
        strategies.some((s) => s.strategy_instance_id === p.left) &&
        strategies.some((s) => s.strategy_instance_id === p.right),
    ) ?? [];
  const valid = pairs
    .filter((p): p is Relationship & { value: number } => p.value !== null)
    .sort((a, b) => a.value - b.value);
  const positive = valid.at(-1);
  const negative = valid[0];
  const collision = exposureGroups(
    book.account.positions.filter((p) =>
      sorted.some((s) => s.strategy_instance_id === p.strategy_instance_id),
    ),
  ).filter(([, ps]) => new Set(ps.map((p) => p.strategy_instance_id)).size > 1);
  const weak = valid.length > 0 && valid.every((p) => Math.abs(p.value) < 0.35);
  const activeNode =
    sorted.find((s) => s.strategy_instance_id === node) ??
    (sorted.length === 1 ? sorted[0] : undefined);
  const category = (s: PaperInstance) =>
    catalog.data?.items.find((l) => l.id === s.strategy_id)?.category ??
    (s.source_type === "MARKETPLACE" ? "Marketplace strategy" : "Custom rules");
  const maxCapital = Math.max(1, ...sorted.map((s) => s.allocated_capital));
  const rows = pairs.filter(
    (p) =>
      coords.has(p.left) &&
      coords.has(p.right) &&
      (!large || p.left === focal || p.right === focal),
  );
  const labels: { x: number; y: number }[] = [];
  const pairText = (p: Relationship) => names[p.left] + " × " + names[p.right];
  const resolved = history !== undefined;
  const routes = rows.map((p, i) => {
    const a = coords.get(p.left)!,
      b = coords.get(p.right)!;
    const dx = b.x - a.x,
      dy = b.y - a.y,
      len = Math.hypot(dx, dy);
    // Find an on-curve badge position clear of the medals, captions and other badges.
    const clear = (q: { x: number; y: number }) =>
      q.x > 26 &&
      q.x < 574 &&
      q.y > 12 &&
      q.y < height - 12 &&
      [...coords.values()].every(
        (n) =>
          Math.hypot(n.x - q.x, n.y - q.y) > 55 &&
          (Math.abs(n.x - q.x) > 96 || q.y < n.y + 29 || q.y > n.y + 82),
      ) &&
      labels.every((l) => Math.abs(l.x - q.x) > 52 || Math.abs(l.y - q.y) > 26);
    function route(bend: number, t: number) {
      const cx = (a.x + b.x) / 2 - (dy / len) * bend,
        cy = (a.y + b.y) / 2 + (dx / len) * bend;
      return {
        cx,
        cy,
        label: {
          x: (1 - t) ** 2 * a.x + 2 * (1 - t) * t * cx + t * t * b.x,
          y: (1 - t) ** 2 * a.y + 2 * (1 - t) * t * cy + t * t * b.y,
        },
      };
    }
    const { cx, cy, label } =
      [36, -36, 72, -72, 110, -110, 160, -160, 210, -210]
        .flatMap((bend) =>
          [0.5, 0.38, 0.62, 0.28, 0.72, 0.46, 0.54].map((t) => route(bend, t)),
        )
        .find((r) => clear(r.label)) ?? route(32, 0.5);
    labels.push(label);
    const missing = p.value === null;
    const stroke = missing ? "#8b9096" : p.value! < 0 ? "#845fa5" : "#317f96";
    return { p, i, a, b, cx, cy, label, missing, stroke };
  });
  return (
    <div className="sc-root">
      <h3>Strategy Constellation</h3>
      {large && (
        <div className="g-controls">
          <label>
            Asset cluster{" "}
            <select
              value={assets.includes(filter) ? filter : "All assets"}
              onChange={(e) => setFilter(e.target.value)}
            >
              {["All assets", ...assets].map((a) => (
                <option key={a}>{a}</option>
              ))}
            </select>
          </label>
          <label>
            Explore connections{" "}
            <select value={focal} onChange={(e) => setFocus(e.target.value)}>
              {visible.map((s) => (
                <option key={s.id} value={s.strategy_instance_id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Zoom{" "}
            <select
              value={zoom}
              onChange={(e) => setZoom(Number(e.target.value))}
            >
              {[1, 1.5, 2].map((z) => (
                <option key={z} value={z}>
                  {z}×
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      <div className="sc-work">
        <div className="sc-stage">
          <div className="sc-bar">
            <span>Historical relationships</span>
            <label>
              <input
                type="checkbox"
                checked={scaled}
                onChange={(e) => setScaled(e.target.checked)}
              />{" "}
              Size by capital
            </label>
          </div>
          <div className="sc-scroll">
            <svg
              viewBox={"0 0 600 " + height}
              style={{
                width: (large ? zoom : 1) * 100 + "%",
                minWidth: visible.length > 3 ? 480 : 320,
              }}
              aria-label="Interactive strategy constellation"
            >
              {routes.map(({ p, a, b, cx, cy, stroke, missing }) => (
                <g
                  key={p.left + ":" + p.right}
                  aria-hidden="true"
                  className={
                    hover && ![p.left, p.right].includes(hover) ? "sc-dim" : ""
                  }
                  style={{ cursor: "pointer" }}
                  onClick={() => choosePair(p)}
                >
                  {" "}
                  <path
                    d={`M${a.x} ${a.y} Q${cx} ${cy} ${b.x} ${b.y}`}
                    stroke="transparent"
                    strokeWidth="18"
                    fill="none"
                  />
                  <path
                    d={`M${a.x} ${a.y} Q${cx} ${cy} ${b.x} ${b.y}`}
                    fill="none"
                    stroke={stroke}
                    strokeWidth={1.4 + 4 * Math.abs(p.value ?? 0)}
                    strokeDasharray={
                      missing
                        ? "1 5"
                        : Math.abs(p.value!) < 0.35
                          ? "5 4"
                          : undefined
                    }
                  />
                </g>
              ))}
              {routes.map(({ p, i, label, stroke }) => {
                return (
                  <g
                    key={p.left + ":" + p.right}
                    role="button"
                    tabIndex={0}
                    aria-label={
                      "Inspect " + names[p.left] + " and " + names[p.right]
                    }
                    aria-pressed={
                      selected?.left === p.left && selected.right === p.right
                    }
                    onClick={() => choosePair(p)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        choosePair(p);
                      }
                    }}
                    className={
                      "sc-edge " +
                      (hover && ![p.left, p.right].includes(hover)
                        ? "sc-dim"
                        : "")
                    }
                    style={{ animationDelay: i * 20 + "ms" }}
                  >
                    <title>
                      {pairText(p)} · {relation(p.value)} · {p.count} paired
                      returns
                    </title>
                    <g transform={`translate(${label.x} ${label.y})`}>
                      <rect
                        x="-24"
                        y="-11"
                        width="48"
                        height="22"
                        rx="11"
                        fill="white"
                        stroke={stroke}
                      />
                      <text y="4" fill={stroke}>
                        {p.value?.toFixed(2) ?? "N/A"}
                      </text>
                    </g>
                  </g>
                );
              })}
              {visible.map((s) => {
                const id = s.strategy_instance_id,
                  pt = coords.get(id)!,
                  asset = assetName(s.instrument),
                  r = scaled
                    ? 30 * Math.sqrt(s.allocated_capital / maxCapital)
                    : 28;
                return (
                  <g
                    key={id}
                    transform={`translate(${pt.x} ${pt.y})`}
                    role="button"
                    tabIndex={0}
                    aria-label={"Inspect " + s.name}
                    aria-pressed={id === activeNode?.strategy_instance_id}
                    onClick={() => chooseNode(id)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        chooseNode(id);
                      }
                    }}
                    onMouseEnter={() => setHover(id)}
                    onMouseLeave={() => setHover(undefined)}
                    onFocus={() => setHover(id)}
                    onBlur={() => setHover(undefined)}
                    className={
                      "sc-node " +
                      (hover &&
                      hover !== id &&
                      !rows.some(
                        (p) =>
                          [p.left, p.right].includes(hover) &&
                          [p.left, p.right].includes(id),
                      )
                        ? "sc-dim"
                        : "")
                    }
                  >
                    <title>
                      {s.name} · {category(s)} · {s.status}
                    </title>
                    <g className="sc-medal">
                      <circle
                        r={r + 6}
                        fill="white"
                        stroke={colors[asset] ?? "#d5dee5"}
                      />
                      <circle r={r} fill={colors[asset] ?? "#d5dee5"} />
                      <circle r={r * 0.79} fill="none" stroke="#ffffffaa" />
                      <text y="5">{asset}</text>
                    </g>
                    <text className="sc-name" y="52">
                      {s.name.length > 22 ? s.name.slice(0, 21) + "…" : s.name}
                    </text>
                    <text className="sc-meta" y="67">
                      {s.source_type === "MARKETPLACE"
                        ? "Marketplace"
                        : "Custom bot"}{" "}
                      · {s.status}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
          {visible.length === 2 && selected?.value != null && (
            <div className="sc-pair-spectrum">
              <small>Historical correlation</small>
              <div className="v4-scale">
                <span>−1</span>
                <div>
                  <i style={{ left: (selected.value + 1) * 50 + "%" }} />
                </div>
                <span>+1</span>
              </div>
            </div>
          )}
          <div className="sc-legend">
            <span>Positive</span>
            <span>Negative</span>
            <span>Dashed · weak</span>
            <span>Dotted · insufficient data</span>
          </div>
        </div>
        <aside className="sc-inspect" aria-label="Relationship inspector">
          <small>
            {activeNode ? "Strategy profile" : "Relationship inspector"}
          </small>
          <div
            key={
              activeNode?.id ??
              (selected ? selected.left + ":" + selected.right : "empty")
            }
            className="sc-content"
          >
            {activeNode && (
              <p>
                {category(activeNode)} · {activeNode.status}
              </p>
            )}
            {selected && !activeNode && (
              <p className="sc-class">{relation(selected.value)}</p>
            )}
            {inspector || (
              <p>
                {sorted.length === 0
                  ? "Activate a strategy to see its profile."
                  : error
                    ? "Historical relationships unavailable."
                    : !resolved && sorted.length > 1
                      ? "Loading historical returns…"
                      : "Select a strategy to inspect its paper exposure."}
              </p>
            )}
          </div>
        </aside>
      </div>
      <div className="sc-summary" aria-label="Portfolio relationship summary">
        {[
          ["Active strategies", sorted.length],
          ["Valid pairs", resolved ? valid.length : "—"],
          [
            "Mean correlation",
            valid.length
              ? (
                  valid.reduce((sum, p) => sum + p.value, 0) / valid.length
                ).toFixed(2)
              : "—",
          ],
          [
            "Strongest positive",
            positive && positive.value > 0 ? positive.value.toFixed(2) : "—",
            positive && positive.value > 0 ? pairText(positive) : "",
          ],
          [
            "Strongest negative",
            negative && negative.value < 0 ? negative.value.toFixed(2) : "—",
            negative && negative.value < 0 ? pairText(negative) : "",
          ],
          [
            "Exposure collisions",
            collision.length,
            "Shared asset and direction",
          ],
        ].map(([label, value, note]) => (
          <div key={label}>
            <small>{label}</small>
            <strong>{value}</strong>
            {note && <small>{note}</small>}
          </div>
        ))}
      </div>
      <p className="sc-observe">
        <b>Guardian observation</b>{" "}
        {weak ? "All measured historical relationships are weak. " : ""}
        {collision.length
          ? collision
              .map(
                ([key, ps]) =>
                  [...new Set(ps.map((p) => p.name))].join(" and ") +
                  " currently share " +
                  key +
                  " exposure.",
              )
              .join(" ")
          : "No active strategies share a nonzero position in the same asset and direction."}
      </p>
    </div>
  );
}
