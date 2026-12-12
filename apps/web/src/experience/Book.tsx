import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { paperApi, PAPER_QUERY } from "../api/paper";
import { ActionError } from "../components/DeskUI";
import { MyStrategies, PaperPortfolio } from "../screens/HistoricalPaper";
import { Intelligence } from "../screens/Intelligence";
import { PortfolioExposure } from "../screens/PortfolioExposure";
import { cash, pct, experience, useFrame, type Cut } from "./api";

export function StrategyBook() {
  const frame = useFrame().data;
  const cache = useQueryClient();
  const action = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "pause" | "resume" }) =>
      paperApi.strategyControl(id, action),
    onSuccess: () =>
      cache.invalidateQueries({ queryKey: ["experience", "frame"] }),
  });
  const [details, show] = useState(false);
  return (
    <>
      <h1>
        My <em>strategies.</em>
      </h1>
      {frame && (
        <>
          <div className="balance-strip">
            <div>
              <small>Paper equity</small>
              <strong>{cash(frame.account.equity)}</strong>
            </div>
            <div>
              <small>Unrealized P&L</small>
              <strong>{cash(frame.account.unrealized_pnl)}</strong>
            </div>
          </div>
          <div className="strategy-shelf">
            {frame.instances.map((s) => (
              <article className="listed-strategy" key={s.id}>
                <small>
                  {s.instrument} · {s.status}
                </small>
                <h2>{s.name}</h2>
                <strong>{cash(s.latest?.equity ?? s.allocated_capital)}</strong>
                <p>
                  {s.latest?.contracts ?? 0} contracts ·{" "}
                  {cash(s.latest?.unrealized_pnl ?? 0)} open P&L
                </p>
                {(s.status === "running" || s.status === "paused") && (
                  <button
                    disabled={action.isPending}
                    onClick={() =>
                      action.mutate({
                        id: s.id,
                        action: s.status === "running" ? "pause" : "resume",
                      })
                    }
                  >
                    {s.status === "running"
                      ? "Pause strategy"
                      : "Resume strategy"}
                  </button>
                )}
              </article>
            ))}
          </div>
          {!frame.instances.length && (
            <p>
              Activate a Marketplace strategy or build a bot to follow it here.
            </p>
          )}
        </>
      )}
      <ActionError error={action.error} />
      <details onToggle={(e) => show(e.currentTarget.open)}>
        <summary>Allocation, lifecycle & trade records</summary>
        {details && (
          <>
            <MyStrategies liveOnly />
            <PaperPortfolio />
          </>
        )}
      </details>
    </>
  );
}
export function GuardianBook({ locked }: { locked: boolean }) {
  const frame = useFrame().data;
  const cache = useQueryClient();
  const [cut, setCut] = useState<Cut | null>();
  const [fills, setFills] = useState<number>();
  const [details, show] = useState(false);
  const risk = useQuery({
    queryKey: [...PAPER_QUERY, "risk"],
    queryFn: ({ signal }) => paperApi.risk(signal),
    refetchInterval: 1300,
  });
  const ids = frame?.instances.map((s) => s.strategy_instance_id) ?? [];
  const history = useQuery({
    queryKey: ["experience", "relationships", ids],
    queryFn: experience.relationships,
    enabled: ids.length > 1,
    staleTime: Infinity,
  });
  const reduce = useMutation({
    mutationFn: async (action: "preview" | "approve") => {
      if (action === "preview") {
        setFills(undefined);
        const result = await experience.previewCut();
        setCut(result.suggestion);
      } else if (cut) {
        const result = await experience.approveCut(cut.snapshot_id);
        setFills(result.fills.length);
        setCut(undefined);
      }
      await Promise.all([
        cache.invalidateQueries({ queryKey: PAPER_QUERY }),
        cache.invalidateQueries({ queryKey: ["experience", "frame"] }),
      ]);
    },
  });
  const book = risk.data;
  const positions = book?.account.positions ?? [];
  const gross = positions.reduce((sum, p) => sum + Math.abs(p.notional), 0);
  const btcShare = gross
    ? positions
        .filter((p) => p.instrument === "BTCUSD")
        .reduce((sum, p) => sum + Math.abs(p.notional), 0) / gross
    : 0;
  const names = new Map(
    frame?.instances.map((s) => [s.strategy_instance_id, s.name]),
  );
  const hasStrategyPosition = positions.some((p) => p.strategy_id !== "MANUAL");
  const urgent = book?.report != null && book.report.es95 >= book.budget * 0.8;
  return (
    <>
      <h1>
        Your portfolio, <em>connected.</em>
      </h1>
      <div className="guardian-bento">
        <section className="exposure-panel">
          <h2>Current exposure</h2>
          <div
            className="exposure-ring"
            style={{
              background: gross
                ? `conic-gradient(#008b78 0 ${btcShare}turn,#609ff5 ${btcShare}turn 1turn)`
                : undefined,
            }}
          >
            <div>
              <small>Gross exposure</small>
              <strong>{cash(gross)}</strong>
            </div>
          </div>
          <p>
            {gross
              ? `BTC ${pct(btcShare)} · ETH ${pct(1 - btcShare)} · long`
              : "No open positions"}
          </p>
          {book?.drawdown != null && (
            <small>Portfolio drawdown {pct(book.drawdown)}</small>
          )}
        </section>
        <section className="relationship-panel">
          <h2>Strategy relationships</h2>
          {!ids.length ? (
            <p>Your first active strategy will appear here.</p>
          ) : (
            <ul className="relationship-nodes">
              {frame?.instances.map((s) => (
                <li key={s.id}>
                  <strong>{s.name}</strong>
                  <span>
                    {s.instrument} ·{" "}
                    {positions.some(
                      (p) => p.strategy_instance_id === s.strategy_instance_id,
                    )
                      ? "Long exposure"
                      : "Flat"}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {!!history.data?.pairs.length && (
            <>
              <h3>Historical return estimates</h3>
              <small>First seven recorded days, before the demo opened</small>
              {history.data.pairs.map((p) => (
                <div className="pair-row" key={p.left + p.right}>
                  <span>
                    {names.get(p.left)} ↔ {names.get(p.right)}
                  </span>
                  <b>
                    {p.value == null
                      ? "Insufficient variation"
                      : p.value.toFixed(2)}
                  </b>
                  <small>{p.count} paired hourly returns</small>
                </div>
              ))}
            </>
          )}
          <ActionError error={history.error} />
          {!!book?.overlap?.length && (
            <>
              <h3>Current position overlap</h3>
              {book.overlap.map((p) => (
                <p key={p.left + p.right}>
                  {names.get(p.left) ?? "Manual"} ↔{" "}
                  {names.get(p.right) ?? "Manual"} · {pct(p.overlap)}
                </p>
              ))}
            </>
          )}
        </section>
      </div>
      <section className="mitigation">
        <h2>Risk preview</h2>
        {book?.report && (
          <p>
            {cash(book.report.es95)} estimated two-day tail loss ·{" "}
            {cash(book.budget)} limit
          </p>
        )}
        {urgent && (
          <p role="status">
            Estimated loss is close to or above the portfolio limit. Review a
            smaller position.
          </p>
        )}
        <button
          disabled={locked || reduce.isPending || !hasStrategyPosition}
          onClick={() => reduce.mutate("preview")}
        >
          Pause & preview a reduction
        </button>
        {cut && (
          <div className="cut-review">
            <h3>Reduce strategy positions</h3>
            <div className="loss-bars">
              {[
                ["Before", cut.before],
                ["After", cut.after],
              ].map(([label, value]) => (
                <div key={label}>
                  <span>
                    {label} · {cash(Number(value))}
                  </span>
                  <i style={{ width: pct(Number(value) / cut.before) }} />
                </div>
              ))}
            </div>
            <p>
              Affected strategies pause. Approval processes the next paper
              candle and reconciles the fills.
            </p>
            <button
              className="action"
              disabled={locked || reduce.isPending || frame?.state !== "paused"}
              onClick={() => reduce.mutate("approve")}
            >
              Approve simulated reduction
            </button>
          </div>
        )}
        {cut === null && (
          <p>
            No eligible whole-contract cut lowers estimated loss. Playback is
            paused.
          </p>
        )}
        {fills != null && (
          <p role="status">
            {fills} simulated reduction fills recorded. Resume the market when
            ready.
          </p>
        )}
        <ActionError error={reduce.error ?? risk.error} />
      </section>
      <details onToggle={(e) => show(e.currentTarget.open)}>
        <summary>
          Exposure factors, correlations & historical comparisons
        </summary>
        {details && (
          <>
            <PortfolioExposure />
            <Intelligence />
          </>
        )}
      </details>
    </>
  );
}
