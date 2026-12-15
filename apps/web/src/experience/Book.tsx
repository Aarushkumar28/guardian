import { StrategyMark } from "./StrategyMark";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { paperApi } from "../api/paper";
import { ActionError } from "../components/DeskUI";
import { MyStrategies, PaperPortfolio } from "../screens/HistoricalPaper";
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

export function StrategyBook() {
  const frame = useFrame(({ account, instances, stopped }) => ({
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
      action: "pause" | "resume" | "stop";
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
              <small>Unrealized P&L</small>
              <strong>{cash(frame.account.unrealized_pnl)}</strong>
            </div>
            <div>
              <small>Realized P&L</small>
              <strong>{cash(frame.account.realized_pnl)}</strong>
            </div>
            <div>
              <small>Reserved strategy capital</small>
              <strong>{cash(frame.account.allocated_capital)}</strong>
            </div>
            <div>
              <small>Available capital</small>
              <strong>{cash(frame.account.unallocated)}</strong>
            </div>
          </div>
          <div className="strategy-shelf portfolio-cards">
            {frame.instances.map((s) => (
              <article className="listed-strategy" key={s.id}>
                <small>
                  {s.instrument} ·{" "}
                  {s.status === "running"
                    ? s.latest?.contracts
                      ? "Running with open exposure"
                      : "Running · waiting for entry"
                    : s.status === "paused"
                      ? s.last_action === "guardian_reduce"
                        ? "Guardian-reduced · entries paused"
                        : "Entries paused"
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
                {s.latest_signal && (
                  <small>
                    Latest signal · {s.latest_signal.side} ·{" "}
                    {new Date(s.latest_signal.ts * 1000)
                      .toISOString()
                      .slice(0, 16)}{" "}
                    UTC
                  </small>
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
                      ? "Pause entries"
                      : "Resume entries"}
                  </button>
                )}
                {!s.released && s.status !== "stopping" && (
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
          {!!frame.stopped?.length && (
            <section>
              <h2>Stopped strategies</h2>
              {frame.stopped.map((s) => (
                <p key={s.id}>
                  <StrategyMark id={s.strategy_id ?? s.id} />
                  {s.name} · Stopped · Capital released
                </p>
              ))}
            </section>
          )}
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
