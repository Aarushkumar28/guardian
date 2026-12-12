import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { paperApi } from "../api/paper";
import { ActionError } from "../components/DeskUI";
import { MyStrategies, PaperPortfolio } from "../screens/HistoricalPaper";
import { cash, useFrame } from "./api";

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
