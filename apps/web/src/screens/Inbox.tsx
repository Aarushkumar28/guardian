import { actionName, actionSentence, strategyName } from "../language";
import { useState } from "react";
import { api } from "../api/client";
import { useAction, useRead } from "../api/hooks";
import type { Intervention } from "../api/types";
import {
  ActionError,
  Confirm,
  Empty,
  Failure,
  LevelChip,
  Loading,
  Panel,
  UsageTable,
} from "../components/DeskUI";
import { isEmpty, money, number } from "../format";
import { ONE } from "../constants";

export function Inbox({ kill }: { kill: boolean }) {
  const q = useRead(["desk", "interventions"], api.interventions);
  const orders = useRead(["desk", "orders"], api.orders);
  const action = useAction();
  const [overrides, setOverrides] = useState<Record<string, Intervention>>({});
  const [confirm, setConfirm] = useState<Intervention | null>(null);
  const [note, setNote] = useState("");
  function decide(item: Intervention, approve: boolean) {
    action.mutate(
      async () => {
        const result = await api.decide(item.id, approve, note);
        setOverrides((old) => ({ ...old, [item.id]: result }));
        setConfirm(null);
        return result;
      },
      { onError: () => setConfirm(null) },
    );
  }
  if (q.isPending) return <Loading />;
  if (q.error)
    return <Failure error={q.error} retry={() => void q.refetch()} />;
  const items = q.data.items
    .map((p) => overrides[p.id] ?? p)
    .slice()
    .reverse();
  return (
    <>
      <div className="toolbar">
        <label>
          Decision note
          <input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Optional review note"
          />
        </label>
        <button onClick={() => void q.refetch()}>Refresh inbox</button>
      </div>
      <ActionError error={action.error} />
      {isEmpty(items) ? (
        <Empty>Inbox is clear. No suggested actions in this run.</Empty>
      ) : null}
      {items.map((p) => (
        <Panel
          key={p.id}
          title={`${strategyName(p.strategy_id)} · ${actionName(p.kind, p.facts)}`}
          aside={<span className="chip">{p.status}</span>}
        >
          <div className="actions">
            <LevelChip level={p.level} />
            <span className="chip">{p.explanation_source}</span>
            <span className="muted">
              Triggered at tick {number(p.tick_index)}
            </span>
          </div>
          <p>{actionSentence(p)}</p>
          <details>
            <summary>Structured facts</summary>
            <pre>{JSON.stringify(p.facts, null, ONE + ONE)}</pre>
          </details>
          {p.kind === "manual_review" ? (
            <p className="notice amber">Needs human review; not executable.</p>
          ) : null}
          {p.status === "proposed" ? (
            <div className="actions">
              {p.kind !== "manual_review" ? (
                <button
                  className="primary"
                  disabled={kill || action.isPending}
                  aria-label={`Approve ${strategyName(p.strategy_id)} ${actionName(p.kind, p.facts)}`}
                  onClick={() => setConfirm(p)}
                >
                  Approve
                </button>
              ) : null}
              <button
                disabled={action.isPending}
                onClick={() => decide(p, false)}
              >
                {p.kind === "manual_review" ? "Dismiss" : "Not now"}
              </button>
              {kill ? (
                <span className="negative">Kill switch blocks approvals.</span>
              ) : null}
            </div>
          ) : (
            <p className="muted">
              {p.status === "executed"
                ? "Already executed. Approving again returns the same result."
                : "Action closed."}
            </p>
          )}
          {p.after_action ? (
            <div className="after-action">
              <h4>After-action what-if</h4>
              <p>
                worst-case loss (95%){" "}
                {money(typeof p.facts.es95 === "number" ? p.facts.es95 : null)}{" "}
                → {money(p.after_action.es95)}{" "}
                <LevelChip level={p.after_action.level} />
              </p>
              {p.after_action.level === "red" ? (
                <p className="notice amber">
                  Risk reduced; further suggested actions may follow.
                </p>
              ) : null}
              <UsageTable items={p.after_action.strategies} />
              <p className="muted">
                After-trade what-if only; replay unchanged.
              </p>
            </div>
          ) : null}
        </Panel>
      ))}
      <Panel title="Reconciled simulated orders">
        {orders.isPending ? (
          <Loading />
        ) : orders.error ? (
          <Failure error={orders.error} retry={() => void orders.refetch()} />
        ) : isEmpty(orders.data.items) ? (
          <Empty>No simulated orders in this run.</Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <caption>
                Simulated reduce-only fills · no exchange orders
              </caption>
              <thead>
                <tr>
                  <th>Strategy / instrument</th>
                  <th>Side / filled</th>
                  <th>Model mark, USD</th>
                  <th>Exposure before → after</th>
                  <th>Reconciliation</th>
                </tr>
              </thead>
              <tbody>
                {orders.data.items.map((o) => (
                  <tr key={o.id}>
                    <th scope="row">
                      {strategyName(o.strategy_id)}
                      <small>{o.symbol}</small>
                    </th>
                    <td>
                      {o.side} {number(o.filled_size)}
                    </td>
                    <td>{money(o.price)}</td>
                    <td>
                      {number(o.position_before)} → {number(o.position_after)}
                    </td>
                    <td>
                      {o.reconciled ? "Reconciled" : "Unreconciled"} ·{" "}
                      {o.reduce_only ? "Reduce-only" : "Not reduce-only"}
                      <small>{o.status}</small>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
      {confirm ? (
        <Confirm
          title={`Approve ${strategyName(confirm.strategy_id)} ${actionName(confirm.kind, confirm.facts)}`}
          label={
            confirm.kind === "scale"
              ? "Confirm simulated reduction"
              : "Confirm entry pause"
          }
          busy={action.isPending}
          onCancel={() => setConfirm(null)}
          onConfirm={() => decide(confirm, true)}
        >
          <p>
            {confirm.kind === "scale"
              ? "This records a simulated reduce-only order and never touches the exchange."
              : "This pauses simulated entries and never touches the exchange."}
          </p>
          <p>{actionSentence(confirm)}</p>
        </Confirm>
      ) : null}
    </>
  );
}
