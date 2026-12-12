import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ActionError } from "../components/DeskUI";
import { ComparisonChart } from "../components/ComparisonChart";
import { PAPER_QUERY } from "../api/paper";
import { Intelligence } from "../screens/Intelligence";
import { GuardianNetwork } from "./GuardianNetwork";
import {
  assetName,
  cash,
  clock,
  experience,
  pct,
  useFrame,
  type Cut,
  type ReductionKind,
  type GuardianSnapshot,
} from "./api";

const views = [
  "Overview",
  "Strategy Intelligence",
  "Stress & Scenarios",
  "Advanced Analytics",
] as const;
function Bars({
  rows,
}: {
  rows: { name: string; value: number; label?: string }[];
}) {
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.value)));
  return (
    <ul className="g-bars">
      {rows.map((r) => (
        <li key={r.name}>
          <div>
            <span>{r.name}</span>
            <strong>{r.label ?? cash(r.value)}</strong>
          </div>
          <div className="g-bar-track">
            <i
              data-sign={Math.sign(r.value)}
              style={{ width: pct(Math.abs(r.value) / max) }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

function Overview({ book }: { book: GuardianSnapshot }) {
  const positions = book.account.positions;
  const byAsset = new Map<string, number>();
  for (const p of positions)
    byAsset.set(
      p.instrument,
      (byAsset.get(p.instrument) ?? 0) + Math.abs(p.notional),
    );
  const ranked = [...byAsset].sort((a, b) => b[1] - a[1]);
  const gross = ranked.reduce((a, [, v]) => a + v, 0);
  const net = positions.reduce((a, p) => a + p.notional, 0);
  const concentration = ranked[0];
  const btcShare = gross ? (byAsset.get("BTCUSD") ?? 0) / gross : 0;
  const utilization = book.report ? book.report.es95 / book.budget : 0;
  const pair = book.overlap
    ?.filter((p) => p.overlap >= 0.7)
    .sort((a, b) => b.overlap - a.overlap)[0];
  let observation =
    "The portfolio is flat. Exposure and estimated loss will update when positions open.";
  if (concentration) {
    observation = `${assetName(concentration[0])} accounts for ${pct(concentration[1] / gross)} of open exposure. Gross exposure is ${book.account.equity > 0 ? pct(gross / book.account.equity) : "unavailable as a share of"} paper equity.`;
    if (pair)
      observation += ` ${book.names[pair.left]} and ${book.names[pair.right]} hold similar directional exposure.`;
  }
  const contributions = Object.entries(book.report?.contributions ?? {})
    .filter(([, v]) => v !== 0)
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
  return (
    <div className="guardian-stack">
      <div className="g-insight">
        <small>Portfolio observation</small>
        <p>{observation}</p>
      </div>
      <div className="guardian-bento">
        <section className="exposure-panel">
          <h2>Market exposure</h2>
          <div
            className="exposure-ring g-ring"
            style={
              {
                "--btc": `${btcShare}turn`,
                background: gross
                  ? "conic-gradient(#008b78 0 var(--btc),#609ff5 var(--btc) 1turn)"
                  : undefined,
              } as React.CSSProperties
            }
          >
            <div>
              <small>Gross</small>
              <strong>{cash(gross)}</strong>
            </div>
          </div>
          {ranked.map(([symbol, v]) => (
            <p key={symbol}>
              {assetName(symbol)} · {pct(v / gross)}
            </p>
          ))}
          <p>
            Net directional exposure <strong>{cash(net)}</strong>
          </p>
          {book.account.equity > 0 && (
            <small>
              {(gross / book.account.equity).toFixed(2)}× gross exposure /
              equity
            </small>
          )}
        </section>
        <section className="g-panel">
          <h2>Paper equity</h2>
          <strong className="g-equity">{cash(book.account.equity)}</strong>
          <ComparisonChart
            height={160}
            label="Paper equity, latest 24 market hours"
            series={[
              {
                label: "Equity",
                color: "#008774",
                points: book.curve.map((m) => ({ ts: m.ts, value: m.equity })),
              },
            ]}
          />
          <h3>Drawdown · {pct(book.drawdown ?? 0)}</h3>
          <ComparisonChart
            height={120}
            label="Drawdown from account high-water mark"
            series={[
              {
                label: "Drawdown in percentage points",
                color: "#ab3f53",
                points: book.curve.map((m) => ({
                  ts: m.ts,
                  value: 100 * m.drawdown,
                })),
              },
            ]}
          />
        </section>
      </div>
      <div className="g-two">
        <section className="g-panel">
          <h2>Capital allocation</h2>
          <Bars
            rows={[
              ...book.instances.map((s) => ({
                name: s.name + " · " + s.id.slice(0, 4),
                value: s.allocated_capital,
              })),
              ...(book.account.manual_reserved
                ? [
                    {
                      name: "Manual reserved",
                      value: book.account.manual_reserved,
                    },
                  ]
                : []),
              { name: "Unallocated", value: book.account.unallocated },
            ]}
          />
        </section>
        <section className="g-panel">
          <h2>Estimated tail loss</h2>
          <strong className="g-equity">
            {book.report ? cash(book.report.es95) : "—"}
          </strong>
          <p>
            {pct(utilization)} of {cash(book.budget)} limit · 95% expected
            shortfall over {book.horizon_days} days
          </p>
          <Bars
            rows={contributions.map(([id, value]) => ({
              name: book.names[id] ?? id,
              value,
            }))}
          />
          <Bars
            rows={Object.entries(book.down_shocks).map(([symbol, value]) => ({
              name: assetName(symbol) + " −10% fixed-position shock",
              value,
            }))}
          />
          <small>Scenario estimates. Positive bars add loss.</small>
        </section>
      </div>
      <section className="g-panel">
        <h2>Guardian activity</h2>
        {book.events.length ? (
          <ol className="g-timeline">
            {book.events.map((e) => (
              <li key={e.id}>
                <time dateTime={new Date(e.ts * 1000).toISOString()}>
                  {new Date(e.ts * 1000).toISOString().slice(5, 10)} ·{" "}
                  {clock(e.ts)} UTC
                </time>
                <strong>{book.names[e.strategy] ?? e.strategy}</strong>
                <span>{e.description}</span>
              </li>
            ))}
          </ol>
        ) : (
          <p>Strategy activations and paper fills will appear here.</p>
        )}
      </section>
    </div>
  );
}
function Stress({ book }: { book: GuardianSnapshot }) {
  const [symbol, setSymbol] = useState("BTCUSD");
  const [move, setMove] = useState(-10);
  const [reference, selectReference] = useState<number>();
  const shock = useQuery({
    queryKey: ["guardian", "shock", symbol, move, book.snapshot_id],
    queryFn: () => experience.shock(symbol, move / 100),
    placeholderData: (old) => old,
  });
  const presets = useQuery({
    queryKey: ["guardian", "shock-presets"],
    queryFn: experience.shockPresets,
    staleTime: Infinity,
  });
  const preset = presets.data?.presets[symbol];
  const [replay, setReplay] = useState<number>();
  const simulation = useQuery({
    queryKey: ["guardian", "replay", replay, book.instances.map((i) => i.id)],
    queryFn: () => experience.historicalStress(replay!),
    enabled: replay !== undefined,
    staleTime: Infinity,
  });
  const s = shock.data;
  return (
    <section className="g-panel g-stress">
      <h2>Shock the market</h2>
      <div className="g-controls">
        <label>
          Asset
          <select
            value={symbol}
            onChange={(e) => {
              setSymbol(e.target.value);
              selectReference(undefined);
            }}
          >
            <option>BTCUSD</option>
            <option>ETHUSD</option>
          </select>
        </label>
        <label>
          Price move · {pct(move / 100)}
          <input
            type="range"
            min="-50"
            max="50"
            step="0.5"
            value={move}
            onChange={(e) => {
              setMove(Number(e.target.value));
              selectReference(undefined);
            }}
          />
        </label>
        {preset && (
          <button
            onClick={() => {
              setMove(preset[1] * 100);
              selectReference(preset[0]);
            }}
          >
            Use strongest recorded decline
          </button>
        )}
      </div>
      {reference && (
        <p>
          Observed move on{" "}
          {new Date(reference * 1000).toISOString().slice(0, 10)} UTC, applied
          to current positions.
        </p>
      )}
      {s && (
        <>
          <div className="g-two">
            <div>
              <small>Estimated change in equity</small>
              <strong className="g-equity">{cash(s.pnl)}</strong>
              <p>
                {pct(Math.max(0, -s.pnl) / s.budget)} of portfolio loss limit
              </p>
            </div>
            <div>
              <small>Remaining equity</small>
              <strong className="g-equity">{cash(s.remaining_equity)}</strong>
              <p>
                {cash(s.exposure)} signed exposure to {assetName(symbol)}
              </p>
            </div>
          </div>
          <Bars
            rows={Object.entries(s.rows).map(([id, value]) => ({
              name: book.names[id] ?? "Manual position",
              value,
            }))}
          />
        </>
      )}
      <small>
        Immediate fixed-position estimate. Trading rules stay frozen during the
        shock. Fees, funding, slippage and liquidation are excluded.
      </small>
      {preset && (
        <details>
          <summary>Replay strategy rules through the recorded day</summary>
          <p>
            Runs today's strategy settings from the start of the recording
            through the chosen day. Positions can carry into the day. Paper fees
            and slippage apply, and funding is excluded.
          </p>
          <button onClick={() => setReplay(preset[0])}>
            Run historical simulation
          </button>
          {replay !== undefined && simulation.isPending && (
            <p role="status">Simulating strategy rules…</p>
          )}
          {simulation.data && (
            <>
              <small>
                Strategy P&L on{" "}
                {new Date(replay! * 1000).toISOString().slice(0, 10)} UTC
              </small>
              <Bars
                rows={Object.entries(simulation.data.rows).flatMap(
                  ([id, value]) =>
                    value === null
                      ? []
                      : [{ name: book.names[id] ?? id, value }],
                )}
              />
              {Object.values(simulation.data.rows).some((v) => v === null) && (
                <p>Some strategies could not warm up on this window.</p>
              )}
            </>
          )}
          <ActionError error={simulation.error} />
        </details>
      )}
      <ActionError error={shock.error ?? presets.error} />
    </section>
  );
}

function Mitigation({
  book,
  locked,
}: {
  book: GuardianSnapshot;
  locked: boolean;
}) {
  const frame = useFrame().data;
  const cache = useQueryClient();
  const [kind, setKind] = useState<ReductionKind>("trim");
  const [cut, setCut] = useState<Cut | null>();
  const [fills, setFills] = useState<number>();
  const action = useMutation({
    mutationFn: async (action: "preview" | "approve") => {
      if (action === "preview") {
        setFills(undefined);
        setCut((await experience.previewCut(kind)).suggestion);
      } else if (cut) {
        setFills(
          (await experience.approveCut(cut.snapshot_id, cut.kind)).fills.length,
        );
        setCut(undefined);
      }
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["guardian", "snapshot"] }),
        cache.invalidateQueries({ queryKey: PAPER_QUERY }),
        cache.invalidateQueries({ queryKey: ["experience", "frame"] }),
      ]);
    },
  });
  const stale = cut && book.snapshot_id !== cut.snapshot_id;
  return (
    <section className="mitigation">
      <h2>Risk mitigation</h2>
      <label>
        Intervention
        <select
          value={kind}
          onChange={(e) => {
            setKind(e.target.value as ReductionKind);
            setCut(undefined);
          }}
          disabled={action.isPending}
        >
          <option value="trim">Trim open strategy positions</option>
          <option value="close">Close open strategy positions</option>
        </select>
      </label>
      {book.report && book.report.es95 >= 0.8 * book.budget && (
        <p role="status">
          Estimated tail loss is using at least 80% of the portfolio limit.
        </p>
      )}
      <button
        disabled={
          locked ||
          action.isPending ||
          !book.account.positions.some((p) => p.strategy_id !== "MANUAL")
        }
        onClick={() => action.mutate("preview")}
      >
        Pause & preview a reduction
      </button>
      {cut && (
        <div className="cut-review">
          <h3>
            {cut.kind === "close"
              ? "Close existing positions"
              : "Reduce existing positions"}
          </h3>
          <p>
            {Object.keys(cut.cuts)
              .map((k) => book.names[k] ?? k)
              .join(", ")}
          </p>
          <Bars
            rows={[
              { name: "Tail loss before", value: cut.before },
              { name: "Tail loss after", value: cut.after },
            ]}
          />
          <p>
            Gross exposure {cash(cut.gross_before)} → {cash(cut.gross_after)} ·{" "}
            {cash(cut.estimated_cost)} estimated fees and slippage at the
            current mark.
          </p>
          <p>
            Affected strategies also pause future entries. Remaining positions
            still carry market risk.
          </p>
          {stale && (
            <p>The portfolio advanced. Preview again before approving.</p>
          )}
          <button
            className="action"
            disabled={
              locked || !!stale || action.isPending || frame?.state !== "paused"
            }
            onClick={() => action.mutate("approve")}
          >
            Approve simulated reduction
          </button>
        </div>
      )}
      {cut === null && (
        <p>No eligible whole-contract reduction lowers estimated tail loss.</p>
      )}
      {fills != null && (
        <p role="status">
          {fills} simulated reduction fills recorded. Resume playback when
          ready.
        </p>
      )}
      <ActionError error={action.error} />
    </section>
  );
}
export function GuardianBook({ locked }: { locked: boolean }) {
  const [view, select] = useState<(typeof views)[number]>("Overview");
  const q = useQuery({
    queryKey: ["guardian", "snapshot"],
    queryFn: experience.guardian,
    refetchInterval: 1300,
  });
  const book = q.data;
  return (
    <>
      <h1>
        Your portfolio, <em>connected.</em>
      </h1>
      <nav aria-label="Guardian views" className="g-subnav">
        {views.map((v) => (
          <button
            key={v}
            aria-current={v === view ? "page" : undefined}
            onClick={() => select(v)}
          >
            {v}
          </button>
        ))}
      </nav>
      {q.isPending && <p role="status">Reading the paper portfolio…</p>}
      <ActionError error={q.error} />
      {book && (
        <>
          {view === "Overview" ? (
            <Overview book={book} />
          ) : view === "Strategy Intelligence" ? (
            <GuardianNetwork book={book} />
          ) : view === "Stress & Scenarios" ? (
            <Stress book={book} />
          ) : (
            <>
              <GuardianNetwork book={book} advanced />
              <details>
                <summary>
                  Compare accumulated paper returns or asset returns
                </summary>
                <p>
                  Paper comparisons require actual marks from the active
                  session. The historical panels above use simulated strategy
                  backtests on an earlier recording.
                </p>
                <Intelligence />
              </details>
            </>
          )}
          {view !== "Advanced Analytics" && (
            <Mitigation book={book} locked={locked} />
          )}
        </>
      )}
    </>
  );
}
