import { StrategyMark } from "./StrategyMark";
import { identity, definition } from "./strategyIdentity";
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ActionError } from "../components/DeskUI";
import { ComparisonChart } from "../components/ComparisonChart";
import { Intelligence } from "../screens/Intelligence";
import { GuardianNetwork } from "./GuardianNetwork";
import { cash, experience, pct, type GuardianSnapshot } from "./api";

const sections = [
  "Risk Analytics",
  "Dependencies",
  "Stress Lab",
  "Strategy Research",
  "Execution & Audit",
] as const;

function Distribution({
  bins,
  label,
}: {
  bins: { start: number; body: number; tail: number }[];
  label: string;
}) {
  const max = Math.max(1, ...bins.map((b) => b.body + b.tail));
  return (
    <div className="v4-hist" role="img" aria-label={label}>
      {bins.map((b) => (
        <div
          key={b.start}
          title={
            label +
            " from " +
            b.start.toPrecision(4) +
            ": " +
            (b.body + b.tail) +
            " observations, " +
            b.tail +
            " in tail"
          }
        >
          <i style={{ height: pct(b.body / max) }} />
          <i style={{ height: pct(b.tail / max) }} />
        </div>
      ))}
    </div>
  );
}

function RiskAnalytics({ book }: { book: GuardianSnapshot }) {
  const data = useQuery({
    queryKey: ["guardian", "distribution", book.snapshot_id],
    queryFn: experience.analytics,
  });
  const positions = book.account.positions;
  const gross = positions.reduce((a, p) => a + Math.abs(p.notional), 0);
  const net = positions.reduce((a, p) => a + p.notional, 0);
  const assets = new Map<string, { gross: number; net: number }>();
  for (const p of positions) {
    const a = assets.get(p.instrument) ?? { gross: 0, net: 0 };
    assets.set(p.instrument, {
      gross: a.gross + Math.abs(p.notional),
      net: a.net + p.notional,
    });
  }
  const r = book.report;
  return (
    <div className="v4-grid">
      <section className="g-panel v4-stack">
        <h2>Portfolio risk</h2>
        <dl className="v4-metrics">
          <div>
            <dt>Gross notional</dt>
            <dd>{cash(gross)}</dd>
          </div>
          <div>
            <dt>Net notional</dt>
            <dd>{cash(net)}</dd>
          </div>
          <div>
            <dt>Gross / equity</dt>
            <dd>
              {book.account.equity > 0 ? pct(gross / book.account.equity) : "—"}
            </dd>
          </div>
          <div>
            <dt>Drawdown</dt>
            <dd>{book.drawdown == null ? "—" : pct(book.drawdown)}</dd>
          </div>
          <div>
            <dt>95% expected shortfall</dt>
            <dd>{r ? cash(r.es95) : "—"}</dd>
          </div>
          <div>
            <dt>95% VaR</dt>
            <dd>{r ? cash(r.var95) : "—"}</dd>
          </div>
          <div>
            <dt>Risk limit used</dt>
            <dd>{r ? pct(r.es95 / book.budget) : "—"}</dd>
          </div>
        </dl>
        <details>
          <summary>Method and uncertainty</summary>
          <p>
            {book.horizon_days}-day losses from seeded synthetic history and
            deterministic stress scenarios. Loss is positive. Expected shortfall
            averages the selected worst 5% tail. VaR marks the loss quantile.
            Bootstrap ES interval{" "}
            {r ? cash(r.ci_low) + " to " + cash(r.ci_high) : "unavailable"}.
            Paper funding is excluded.
          </p>
        </details>
      </section>
      <section className="g-panel">
        <h2>Scenario loss distribution</h2>
        {!book.account.positions.length ? (
          <p>Scenario losses appear after the first position opens.</p>
        ) : data.data?.snapshot_id === book.snapshot_id &&
          data.data.distribution.length ? (
          <>
            <Distribution
              bins={data.data.distribution}
              label="Scenario loss in USD"
            />
            <small>
              {data.data.count} scenarios · red highlights the ES tail
            </small>
          </>
        ) : (
          <p>
            {data.isFetching
              ? "Loading current scenarios…"
              : "No matching scenario distribution available."}
          </p>
        )}
        <ActionError error={data.error} />
      </section>
      <section className="g-panel">
        <h2>Asset exposure</h2>
        {[...assets].map(([k, a]) => (
          <p key={k}>
            {k} · gross {cash(a.gross)} · net {cash(a.net)}
          </p>
        ))}
        {!assets.size && <p>Portfolio is flat.</p>}
      </section>
      <section className="g-panel">
        <h2>Expected shortfall contributions</h2>
        {Object.entries(r?.contributions ?? {}).map(([id, v]) => (
          <p key={id}>
            {book.names[id] ?? id} · {cash(v)}
          </p>
        ))}
      </section>
    </div>
  );
}

function Research({ book }: { book: GuardianSnapshot }) {
  const ids = book.instances.map((i) => i.id);
  const [hidden, setHidden] = useState<string[]>([]);
  const q = useQuery({
    queryKey: ["guardian", "research", ids],
    queryFn: experience.research,
  });
  if (q.isPending) return <p>Loading session backtests…</p>;
  return (
    <section className="guardian-stack">
      <h2>Session-price strategy research</h2>
      <p>
        Seven-day simulated backtests. Hourly volatility and Sharpe use at least
        30 returns. Sharpe assumes a zero hourly risk-free rate. Figures are per
        period.
      </p>
      <ActionError error={q.error} />
      {!q.data?.items.length && (
        <p>Subscribe a strategy to see historical research.</p>
      )}
      {!!q.data?.items.length && (
        <>
          <fieldset className="g-controls">
            <legend>Compare equity indexed to 100</legend>
            {q.data.items.map((item) => (
              <label key={item.id}>
                <input
                  type="checkbox"
                  checked={!hidden.includes(item.id)}
                  onChange={() =>
                    setHidden((v) =>
                      v.includes(item.id)
                        ? v.filter((id) => id !== item.id)
                        : [...v, item.id],
                    )
                  }
                />
                {book.names[item.id] ?? item.id}
              </label>
            ))}
          </fieldset>
          {q.data.items.some((i) => !hidden.includes(i.id)) && (
            <ComparisonChart
              label="Selected strategy equity indexed to 100"
              series={q.data.items
                .map((item) => ({
                  id: item.id,
                  label: book.names[item.id] ?? item.id,
                  color: identity(definition(book.instances, item.id)).color,
                  points: item.equity,
                }))
                .filter((item) => !hidden.includes(item.id))}
            />
          )}
        </>
      )}
      {q.data?.items
        .filter((i) => !hidden.includes(i.id))
        .map((item) => {
          const min = Math.min(...item.returns),
            max = Math.max(...item.returns),
            width = (max - min) / 16 || 1;
          const bins = Array.from({ length: 16 }, (_, i) => ({
            start: min + i * width,
            body: 0,
            tail: 0,
          }));
          for (const r of item.returns)
            bins[Math.min(15, Math.floor((r - min) / width))].body++;
          return (
            <section className="g-panel" key={item.id}>
              <h3>{book.names[item.id] ?? item.id}</h3>
              <p>
                Return {pct(item.metrics.total_return)} · Max drawdown{" "}
                {pct(item.metrics.max_drawdown)} ·{" "}
                {item.metrics.completed_trades} completed trades · Win rate{" "}
                {item.metrics.win_rate == null
                  ? "—"
                  : pct(item.metrics.win_rate)}
              </p>
              <p>
                Hourly volatility{" "}
                {item.volatility == null ? "—" : pct(item.volatility)} · Hourly
                Sharpe {item.sharpe?.toFixed(2) ?? "—"} · n=
                {item.returns.length}
              </p>
              {!!item.returns.length && (
                <Distribution bins={bins} label="Hourly return distribution" />
              )}
            </section>
          );
        })}
    </section>
  );
}

function Audit({ book }: { book: GuardianSnapshot }) {
  const q = useQuery({
    queryKey: ["guardian", "audit-receipts", book.fill_count],
    queryFn: experience.audit,
  });
  const stamp = (t: number | undefined) =>
    t
      ? new Date(t * 1000).toISOString().replace("T", " ").slice(0, 16) + " UTC"
      : "—";
  return (
    <section className="g-panel">
      <h2>Intervention audit</h2>
      <ActionError error={q.error} />
      {q.isPending ? (
        <p>Reading intervention receipts…</p>
      ) : (
        !q.data?.items.length && <p>No approved interventions.</p>
      )}
      {q.data?.items.map((r) => (
        <details key={r.snapshot_id}>
          <summary>
            {r.fills.length} simulated fills · {stamp(r.executed_at)}
          </summary>
          {r.proposal && (
            <>
              <p>
                Proposal mark {stamp(r.proposal.market_as_of)} · projected ES{" "}
                {cash(r.proposal.before)} → {cash(r.proposal.after)} ·
                recalculated {cash(r.actual_es)}
              </p>
              <p>
                Review trigger{" "}
                {r.proposal.reason ?? "User requested a reduction"} · estimated
                costs {cash(r.proposal.estimated_cost)} · confirmed costs{" "}
                {r.actual_cost == null ? "—" : cash(r.actual_cost)}
              </p>
              <p>
                Proposal marks{" "}
                {Object.entries(r.proposal.marks ?? {})
                  .map(([k, v]) => k + " " + cash(v))
                  .join(" · ")}
              </p>
            </>
          )}
          {r.fills.map((f) => (
            <p key={(f.strategy ?? "") + f.order_id}>
              <StrategyMark id={definition(book.instances, f.strategy ?? "")} />
              {book.names[f.strategy ?? ""] ?? f.strategy} · sold {f.contracts}{" "}
              at {cash(f.price)} · fee {cash(f.fee)} · {stamp(f.ts)}
            </p>
          ))}
          <p>
            Entries paused{" "}
            {r.entries_paused?.map((id) => book.names[id] ?? id).join(", ") ??
              "—"}
          </p>
        </details>
      ))}
    </section>
  );
}

export function ProTerminal({
  book,
  stress,
  auditFirst = false,
}: {
  book: GuardianSnapshot;
  stress: ReactNode;
  auditFirst?: boolean;
}) {
  const [view, setView] = useState<(typeof sections)[number]>(
    auditFirst ? "Execution & Audit" : "Risk Analytics",
  );
  const [source, setSource] = useState("prefix");
  return (
    <div className="guardian-stack">
      <nav className="g-subnav" aria-label="Pro terminal">
        {sections.map((s) => (
          <button
            key={s}
            aria-current={s === view ? "page" : undefined}
            onClick={() => setView(s)}
          >
            {s}
          </button>
        ))}
      </nav>
      {view === "Risk Analytics" ? (
        <RiskAnalytics book={book} />
      ) : view === "Stress Lab" ? (
        stress
      ) : view === "Strategy Research" ? (
        <Research book={book} />
      ) : view === "Execution & Audit" ? (
        <Audit book={book} />
      ) : (
        <div className="guardian-stack">
          <label>
            Return source{" "}
            <select value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="prefix">Session-price strategy backtests</option>
              <option value="registry">
                Saved runs, paper marks and asset returns
              </option>
            </select>
          </label>
          {source === "prefix" ? (
            <GuardianNetwork book={book} advanced />
          ) : (
            <>
              <p>
                This comparison uses saved backtests, accumulated paper marks or
                observed asset returns. The on-demand session-price backtests
                are available in the other source.
              </p>
              <Intelligence />
            </>
          )}
        </div>
      )}
    </div>
  );
}
