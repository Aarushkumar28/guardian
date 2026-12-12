import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ActionError } from "../components/DeskUI";
import { ComparisonChart } from "../components/ComparisonChart";
import { PAPER_QUERY } from "../api/paper";
import { Intelligence } from "../screens/Intelligence";
import { MarkedAmount } from "./MarkedAmount";
import { exposureGroups } from "./exposureGroups";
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
  "Market Scenarios",
  "Interventions",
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

function useReductionOptions(book: GuardianSnapshot) {
  return useQuery({
    queryKey: ["guardian", "options", book.snapshot_id],
    queryFn: experience.cutOptions,
    enabled: book.account.positions.some(
      (p) => p.strategy_id !== "MANUAL" && p.contracts > 0,
    ),
    placeholderData: (old) => old,
  });
}
function Overview({
  book,
  review,
}: {
  book: GuardianSnapshot;
  review: () => void;
}) {
  const positions = book.account.positions;
  const choices = useReductionOptions(book);
  const trim =
    choices.data?.snapshot_id === book.snapshot_id
      ? choices.data.options.find((o) => o.kind === "trim")
      : undefined;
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
  const collisions = exposureGroups(positions)
    .filter(([, ps]) => ps.length > 1)
    .map(([label, ps]) => ({
      label,
      names: ps.map((p) => p.name).join(" and "),
      amount: ps.reduce((v, p) => v + Math.abs(p.notional), 0),
    }))
    .sort((a, b) => b.amount - a.amount);
  const collision = collisions[0];
  const share = (value: number) =>
    book.account.equity > 0
      ? pct(value / book.account.equity) + " of paper equity"
      : "equity share unavailable";
  const observation = collision
    ? `${collision.names} both carry ${collision.label} exposure. Together they hold ${cash(collision.amount)}, or ${share(collision.amount)}.`
    : concentration
      ? `${assetName(concentration[0])} is the largest exposure at ${cash(concentration[1])}, or ${share(concentration[1])}.`
      : "Your portfolio is flat. There is no open market exposure.";
  const slices = [
    ...book.instances.map((i) => ({
      name: i.name,
      value: i.allocated_capital,
    })),
    { name: "Manual reserve", value: book.account.manual_reserved ?? 0 },
    { name: "Unallocated", value: book.account.unallocated },
  ].filter((i) => i.value > 0);
  const pool = slices.reduce((v, i) => v + i.value, 0);
  const contributions = Object.entries(book.report?.contributions ?? {})
    .filter(([, v]) => v !== 0)
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
  return (
    <div className="guardian-stack">
      <div className="g-insight">
        <small>
          {collision ? "Shared directional exposure" : "Portfolio observation"}
        </small>
        <p>{observation}</p>
        {book.report && utilization >= 0.8 && (
          <strong className="risk-alert" data-breach={utilization >= 1}>
            Tail loss uses {pct(utilization)} of the {cash(book.budget)} limit.
          </strong>
        )}
        {positions.some((p) => p.strategy_id !== "MANUAL") && (
          <button onClick={review}>
            {trim
              ? "Preview trim · " +
                cash(trim.before - trim.after) +
                " lower estimated tail loss"
              : "Review position reductions →"}
          </button>
        )}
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
              <strong>
                <MarkedAmount value={gross} />
              </strong>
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
          <strong className="g-equity">
            <MarkedAmount value={book.account.equity} />
          </strong>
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
          <small>
            Last 24 market hours · Current drawdown{" "}
            {book.drawdown == null ? "—" : pct(book.drawdown)}
          </small>
        </section>
      </div>
      <div className="g-two">
        <section className="g-panel">
          <h2>Capital allocation</h2>
          <div className="capital-stack">
            {slices.map((r, i) => (
              <i
                key={i}
                style={{
                  flex: r.value,
                  background: palette[i % palette.length],
                }}
                title={r.name + " · " + cash(r.value)}
              />
            ))}
          </div>
          {slices.map((r, i) => (
            <p className="capital-key" key={i}>
              <i style={{ background: palette[i % palette.length] }} />
              {r.name}
              <strong>{pct(r.value / pool)}</strong>
            </p>
          ))}
          <small>
            Share of {cash(pool)} allocated, reserved and available capital.
          </small>
        </section>
        <section className="g-panel">
          <h2>Estimated tail loss</h2>
          <strong className="g-equity">
            {book.report ? cash(book.report.es95) : "—"}
          </strong>
          <p>
            {book.report ? pct(utilization) : "—"} of {cash(book.budget)} limit
            · 95% expected shortfall over {book.horizon_days} days
          </p>
          <meter
            aria-label="Expected shortfall as a share of limit"
            min={0}
            max={1}
            value={Math.min(1, utilization)}
          />
          <details>
            <summary>Strategy contributions to tail loss</summary>
            <Bars
              rows={contributions.map(([id, value]) => ({
                name: book.names[id] ?? id,
                value,
              }))}
            />
            <small>Positive amounts add to estimated loss.</small>
          </details>
        </section>
      </div>
      <Timeline book={book} />
    </div>
  );
}
const palette = ["#4379af", "#8982b4", "#379389", "#c08d49", "#a7b8c1"];
function Timeline({ book }: { book: GuardianSnapshot }) {
  const [all, setAll] = useState(false);
  const q = useQuery({
    queryKey: ["guardian", "audit", book.snapshot_id],
    queryFn: experience.history,
    enabled: all,
  });
  const events = all
    ? (q.data?.events ?? book.events)
    : book.events.slice(0, 4);
  const grouped = new Map<number, typeof events>();
  for (const e of events) grouped.set(e.ts, [...(grouped.get(e.ts) ?? []), e]);
  return (
    <section className="g-panel">
      <div className="g-heading">
        <h2>Portfolio activity</h2>
        <button onClick={() => setAll(!all)}>
          {all ? "Show recent" : "Full history"}
        </button>
      </div>
      {!events.length && <p>Strategy activations and fills appear here.</p>}
      <ol className="v3-timeline">
        {[...grouped].map(([ts, items]) => (
          <li key={ts}>
            <time>
              {new Date(ts * 1000).toISOString().slice(0, 10)} · {clock(ts)} UTC
            </time>
            {items.map((e) => (
              <p key={e.id}>
                <b>{book.names[e.strategy] ?? e.strategy}</b> · {e.description}
              </p>
            ))}
          </li>
        ))}
      </ol>
      <ActionError error={q.error} />
    </section>
  );
}
function Stress({ book, cut }: { book: GuardianSnapshot; cut?: Cut }) {
  const [symbol, setSymbol] = useState("BTCUSD");
  const [move, setMove] = useState(-10);
  const [reference, selectReference] = useState<number>();
  const shock = useQuery({
    queryKey: [
      "guardian",
      "shock",
      symbol,
      move,
      book.snapshot_id,
      cut?.kind,
      cut?.snapshot_id,
    ],
    queryFn: () => experience.shock(symbol, move / 100, cut),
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
      <h2>Market scenarios</h2>
      <div className="g-controls">
        {(
          [
            ["Correction", -10],
            ["Crash", -30],
            ["Rally", 15],
          ] as const
        ).map(([label, n]) => (
          <button
            aria-pressed={move === n}
            key={label}
            onClick={() => {
              setMove(n);
              selectReference(undefined);
            }}
          >
            {label}
          </button>
        ))}
      </div>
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
          <div className="shock-path">
            <svg
              viewBox="0 0 400 96"
              role="img"
              aria-label={"Illustrative price move " + pct(move / 100)}
            >
              <path d="M8 48H392" stroke="#adb9bf" strokeDasharray="3 5" />
              <path
                d={`M8 48 C170 48,245 ${48 - move * 0.8},392 ${48 - move * 0.8}`}
                stroke={move < 0 ? "#a24253" : "#447bb5"}
                fill="none"
                strokeWidth="4"
              />
            </svg>
            <small>
              {s.mark != null && (
                <>
                  {cash(s.mark)} → {cash(s.mark * (1 + move / 100))} ·{" "}
                </>
              )}
              Illustrative price move · {pct(move / 100)} · fixed positions
            </small>
          </div>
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
          {s.mitigated_pnl != null ? (
            <p className="g-insight">
              Same shock after proposed {cut?.kind}:{" "}
              <strong>{cash(s.mitigated_pnl)}</strong> P&L before execution
              costs.
            </p>
          ) : (
            <small>
              Preview an intervention to compare it under this same shock.
            </small>
          )}
          <h3>Strategy P&amp;L</h3>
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
  cut,
  setCut,
  scenarios,
}: {
  book: GuardianSnapshot;
  locked: boolean;
  cut: Cut | null | undefined;
  setCut: (c: Cut | null | undefined) => void;
  scenarios: () => void;
}) {
  const frame = useFrame().data;
  const cache = useQueryClient();
  const [result, setResult] = useState<{
    fills: number;
    es: number;
    gross: number;
    before: number;
  }>();
  const action = useMutation({
    mutationFn: async (kind: ReductionKind | "approve") => {
      if (kind === "approve" && cut) {
        const receipt = await experience.approveCut(cut.snapshot_id, cut.kind);
        setResult({
          fills: receipt.fills.length,
          es: receipt.actual_es,
          gross: receipt.actual_gross,
          before: cut.before,
        });
        setCut(undefined);
      } else if (kind !== "approve") {
        setResult(undefined);
        setCut((await experience.previewCut(kind)).suggestion);
      }
      await Promise.all(
        [["guardian", "snapshot"], PAPER_QUERY, ["experience", "frame"]].map(
          (queryKey) => cache.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
  const choices = useReductionOptions(book);
  const eligible = book.account.positions.some(
    (p) => p.strategy_id !== "MANUAL" && p.contracts > 0,
  );
  const options = eligible ? choices.data?.options : [];
  return (
    <section className="guardian-stack">
      <h2>Guardian interventions</h2>
      {choices.data?.as_of && eligible && (
        <small>
          Estimates at{" "}
          {new Date(choices.data.as_of * 1000)
            .toISOString()
            .slice(0, 16)
            .replace("T", " ")}{" "}
          UTC. Preview checks the current book.
        </small>
      )}
      {options?.length === 0 && (
        <div className="flow-empty">
          No eligible reduction lowers estimated tail loss. Manual positions are
          suggestion-only.
        </div>
      )}
      <div className="g-two">
        {options?.map((option) => {
          const kind = option.kind;
          return (
            <article className="intervention-choice" key={kind}>
              <small>Reduce-only · paper</small>
              <h3>
                {kind === "trim"
                  ? "Trim open positions"
                  : "Close strategy positions"}
              </h3>
              <p>
                {Object.keys(option.cuts)
                  .map((k) => book.names[k] ?? k)
                  .join(" · ")}
              </p>
              <p>
                {kind === "trim"
                  ? "Keep part of each eligible position."
                  : "Remove eligible strategy exposure."}{" "}
                Approval also pauses affected entries.
              </p>
              <div className="option-impact">
                <strong>{pct(1 - option.after / option.before)}</strong> lower
                projected tail loss
              </div>
              <p>
                {cash(option.before)} → {cash(option.after)} remaining
              </p>
              <p>
                Gross {cash(option.gross_before)} → {cash(option.gross_after)} ·
                Estimated cost {cash(option.estimated_cost)}
              </p>
              <button
                disabled={locked || action.isPending}
                onClick={() => action.mutate(kind)}
              >
                Pause replay &amp; preview {kind}
              </button>
            </article>
          );
        })}
      </div>
      <ActionError error={choices.error} />
      {eligible && choices.isPending && (
        <p role="status">Checking feasible reductions…</p>
      )}
      {cut && (
        <section className="cut-review">
          <small>
            Projection ·{" "}
            {Object.keys(cut.cuts)
              .map((k) => book.names[k] ?? k)
              .join(", ")}
          </small>
          <h2>
            {pct((cut.before - cut.after) / cut.before)} less estimated tail
            loss
          </h2>
          <Bars
            rows={[
              { name: "Current tail loss", value: cut.before },
              { name: "Projected remaining loss", value: cut.after },
            ]}
          />
          <Bars
            rows={[
              { name: "Current gross exposure", value: cut.gross_before },
              { name: "Projected exposure", value: cut.gross_after },
            ]}
          />
          <p>
            {cash(cut.estimated_cost)} estimated fees and slippage. Next-fill
            prices can differ.
          </p>
          <button onClick={scenarios}>Compare market shock</button>
          <button
            className="action"
            disabled={
              locked ||
              action.isPending ||
              frame?.state !== "paused" ||
              book.snapshot_id !== cut.snapshot_id
            }
            onClick={() => action.mutate("approve")}
          >
            Approve simulated {cut.kind}
          </button>
          {book.snapshot_id !== cut.snapshot_id && (
            <p>Portfolio changed. Preview again.</p>
          )}
        </section>
      )}
      {cut === null && (
        <p>No whole-contract reduction lowered estimated loss.</p>
      )}
      {result && (
        <div className="g-insight" role="status">
          <h3>{result.fills} simulated fills confirmed</h3>
          <p>
            Measured tail loss {cash(result.before)} → {cash(result.es)}.
            Remaining gross exposure {cash(result.gross)} at the new mark.
          </p>
        </div>
      )}
      <small>
        Preview pauses the replay clock. Strategy entries pause only on
        approval.
      </small>
      <ActionError error={action.error} />
    </section>
  );
}
export function GuardianBook({ locked }: { locked: boolean }) {
  const [pro, setPro] = useState(
    () => localStorage.getItem("guardian-view-mode") === "pro",
  );
  const [view, select] = useState<(typeof views)[number]>("Overview");
  const [cut, setCut] = useState<Cut | null>();
  const q = useQuery({
    queryKey: ["guardian", "snapshot"],
    queryFn: experience.guardian,
    refetchInterval: 1300,
  });
  const book = q.data;
  return (
    <div className="guardian-v3">
      <header className="guardian-mast">
        <div>
          <small>Paper portfolio</small>
          <h1>Guardian</h1>
        </div>
        <div className="mode-toggle" aria-label="Experience mode">
          {["Insights", "Pro"].map((m) => (
            <button
              key={m}
              aria-pressed={pro === (m === "Pro")}
              onClick={() => {
                setPro(m === "Pro");
                localStorage.setItem("guardian-view-mode", m.toLowerCase());
              }}
            >
              {m}
            </button>
          ))}
        </div>
      </header>
      {!pro && (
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
      )}
      {q.isPending && <p role="status">Reading the paper portfolio…</p>}
      <ActionError error={q.error} />
      {book && (
        <div key={pro ? "Pro" : view} className="guardian-content">
          {pro ? (
            <div className="guardian-stack">
              <GuardianNetwork book={book} advanced />
              <details className="g-panel">
                <summary>
                  Calculation methodology &amp; exposure factors
                </summary>
                <p>
                  Expected shortfall averages losses in the worst 5% of seeded
                  scenarios over {book.horizon_days} days. Positive
                  contributions add loss. The market shock holds positions
                  fixed. Simulated execution excludes funding.
                </p>
                <p>
                  {book.report
                    ? cash(book.report.es95) +
                      " estimated loss; bootstrap interval " +
                      cash(book.report.ci_low) +
                      " to " +
                      cash(book.report.ci_high)
                    : "No estimate available"}
                  . Gross sums absolute marked dollars. Net sums signed dollars.
                  Exposure overlap compares current factor directions.
                  Historical correlations use paired hourly strategy returns
                  with a minimum of 30 observations.
                </p>
                {book.exposures?.map((e) => (
                  <p key={e.strategy_id}>
                    {book.names[e.strategy_id] ?? e.strategy_id} ·{" "}
                    {Object.entries(e.by_underlying)
                      .map(([k, v]) => k + " delta " + cash(v.dollar_delta))
                      .join(", ")}
                  </p>
                ))}
              </details>
              <details className="g-panel">
                <summary>Historical stress testing</summary>
                <Stress book={book} />
              </details>
              <details className="g-panel">
                <summary>
                  Saved runs, paper returns &amp; asset analysis
                </summary>
                <Intelligence />
              </details>
            </div>
          ) : view === "Overview" ? (
            <Overview book={book} review={() => select("Interventions")} />
          ) : view === "Strategy Intelligence" ? (
            <GuardianNetwork book={book} />
          ) : view === "Market Scenarios" ? (
            <Stress
              book={book}
              cut={cut?.snapshot_id === book.snapshot_id ? cut : undefined}
            />
          ) : (
            <Mitigation
              book={book}
              locked={locked}
              cut={cut}
              setCut={setCut}
              scenarios={() => select("Market Scenarios")}
            />
          )}
        </div>
      )}
    </div>
  );
}
