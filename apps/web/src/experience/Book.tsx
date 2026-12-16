import { StrategyMark } from "./StrategyMark";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { paperApi } from "../api/paper";
import { ActionError } from "../components/DeskUI";
import { PaperPortfolio } from "../screens/HistoricalPaper";
import { cash, useFrame } from "./api";

import { Spark } from "./MarketCanvas";
function StrategyEquity({ id }: { id: string }) {
  const detail = useQuery({
    queryKey: ["paper", "equity-history", id],
    queryFn: ({ signal }) => paperApi.detail(id, signal),
    refetchInterval: 15000,
  });
  const marks = detail.data?.equity;
  return marks && marks.length > 1 ? (
    <figure className="book-equity">
      <figcaption>Simulated equity</figcaption>
      <Spark values={marks.map((m) => m.equity)} />
    </figure>
  ) : null;
}

export function StrategyBook({
  analyze,
  rehearse,
}: {
  analyze: () => void;
  rehearse?: React.ReactNode;
}) {
  const frame = useFrame(({ account, instances, stopped, state }) => ({
    state,
    stopped,
    account,
    instances,
  })).data;
  const cache = useQueryClient();
  const action = useMutation({
    mutationFn: ({
      id,
      action,
      policy,
    }: {
      id: string;
      action: "start" | "pause" | "resume" | "stop";
      policy?: "retain" | "close";
    }) => paperApi.strategyControl(id, action, policy),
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
              <small>Allocated capital</small>
              <strong>{cash(frame.account.allocated_capital)}</strong>
            </div>
            <div>
              <small>Available capital</small>
              <strong>{cash(frame.account.unallocated)}</strong>
            </div>
            <div>
              <small>Total P&amp;L</small>
              <strong>
                {cash(frame.account.equity - frame.account.initial_capital)}
              </strong>
            </div>
            <div>
              <small>Active strategies</small>
              <strong>{frame.account.active_strategies}</strong>
            </div>
          </div>
          <div className="g-controls">
            <button onClick={analyze}>Analyze in Guardian</button>
            {rehearse}
          </div>
          <div className="strategy-shelf portfolio-cards">
            {[...frame.instances, ...(frame.stopped ?? [])].map((s) => (
              <article className="listed-strategy" key={s.id}>
                <small>
                  {s.source_type === "MARKETPLACE"
                    ? "Marketplace"
                    : "Custom Bot"}{" "}
                  · {s.instrument} ·{" "}
                  {s.status === "running"
                    ? s.latest?.contracts
                      ? "Running with open exposure"
                      : "Running · waiting for entry"
                    : s.status === "paused"
                      ? s.last_action === "guardian_reduce"
                        ? "Guardian-reduced · entries paused"
                        : "Entries paused"
                      : s.status === "stopped"
                        ? s.last_action === "session_complete"
                          ? s.latest?.contracts
                            ? "Rehearsal finished — position retained"
                            : "Rehearsal finished"
                          : s.latest?.contracts
                            ? "Stopped — position retained"
                            : "Stopped"
                        : s.status === "subscribed"
                          ? "Ready to start"
                          : s.status}
                </small>
                <h2>
                  <StrategyMark id={s.strategy_id ?? s.id} />
                  {s.name}
                </h2>
                <strong>{cash(s.latest?.equity ?? s.allocated_capital)}</strong>
                <StrategyEquity id={s.id} />
                <p>
                  {s.latest?.contracts ?? 0} contracts ·{" "}
                  {cash(s.latest?.unrealized_pnl ?? 0)} open P&L
                </p>
                <p>
                  Allocated {cash(s.allocated_capital)} · Realized{" "}
                  {s.latest
                    ? cash(s.latest.realized_pnl)
                    : "Awaiting first mark"}
                </p>
                {s.latest_signal ? (
                  <small>
                    Latest signal · {s.latest_signal.side} ·{" "}
                    {new Date(s.latest_signal.ts * 1000)
                      .toISOString()
                      .slice(0, 16)}{" "}
                    UTC
                  </small>
                ) : (
                  <small>No signal yet</small>
                )}
                {frame.account.positions.some(
                  (p) =>
                    p.strategy_instance_id === s.strategy_instance_id &&
                    frame.account.positions.some(
                      (q) =>
                        q.strategy_instance_id !== p.strategy_instance_id &&
                        q.instrument === p.instrument &&
                        Math.sign(q.notional) === Math.sign(p.notional),
                    ),
                ) && (
                  <p>
                    Guardian detected shared directional exposure in{" "}
                    {s.instrument}.
                  </p>
                )}
                {s.status === "paused" && (
                  <small>
                    Existing contracts remain exposed while entries are paused.
                  </small>
                )}
                {s.status === "subscribed" && frame.state !== "completed" && (
                  <button
                    disabled={action.isPending}
                    onClick={() => action.mutate({ id: s.id, action: "start" })}
                  >
                    Start strategy
                  </button>
                )}
                {frame.state !== "completed" &&
                  (s.status === "running" || s.status === "paused") && (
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
                        ? "Pause entries"
                        : "Resume entries"}
                    </button>
                  )}
                {frame.state !== "completed" &&
                  !s.released &&
                  s.status !== "stopping" && (
                    <details>
                      <summary>Stop strategy…</summary>
                      <p>
                        Stop cancels pending entries. Flat strategies release
                        their capital. Open positions stay exposed until closed.
                      </p>
                      {s.status !== "stopped" && (
                        <button
                          disabled={action.isPending}
                          onClick={() =>
                            action.mutate({
                              id: s.id,
                              action: "stop",
                              policy: "retain",
                            })
                          }
                        >
                          Stop and retain position
                        </button>
                      )}
                      {!!s.latest?.contracts && (
                        <button
                          disabled={action.isPending}
                          onClick={() =>
                            action.mutate({
                              id: s.id,
                              action: "stop",
                              policy: "close",
                            })
                          }
                        >
                          Stop and close at next open
                        </button>
                      )}
                    </details>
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
        <summary>Financial details</summary>
        {details && (
          <>
            <PaperPortfolio />
          </>
        )}
      </details>
    </>
  );
}
