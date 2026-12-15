import { auditSentence } from "../language";
import { useState } from "react";
import { api } from "../api/client";
import { useAction, useRead } from "../api/hooks";
import type { Verification } from "../api/types";
import {
  ActionError,
  Empty,
  Failure,
  Loading,
  Panel,
} from "../components/DeskUI";
import { isEmpty, number, utc } from "../format";
import { ONE } from "../constants";
export function Audit() {
  const [filter, setFilter] = useState("");
  const [type, setType] = useState("");
  const [verified, setVerified] = useState<Verification | null>(null);
  const q = useRead(["desk", "audit", type], (signal) =>
    api.audit(type, signal),
  );
  const action = useAction();
  return (
    <>
      <div className="toolbar">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setType(filter);
          }}
        >
          <label>
            Event type
            <input
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="All types"
            />
          </label>
          <button type="submit">Apply filter</button>
        </form>
        <button
          disabled={action.isPending}
          onClick={() =>
            action.mutate(async () => {
              const v = await api.verify();
              setVerified(v);
              return v;
            })
          }
        >
          Verify chain
        </button>
      </div>
      <ActionError error={action.error} />
      {verified ? (
        <p
          role="status"
          className={`notice ${verified.valid ? "green" : "error"}`}
        >
          Chain {verified.valid ? "valid" : "INVALID"} ·{" "}
          {number(verified.count)} rows
          {verified.broken_at ? ` · broken at ${verified.broken_at}` : ""}
        </p>
      ) : null}
      <Panel title="Append-only audit">
        {q.isPending ? (
          <Loading />
        ) : q.error ? (
          <Failure error={q.error} retry={() => void q.refetch()} />
        ) : isEmpty(q.data.items) ? (
          <Empty>No audit events</Empty>
        ) : (
          <>
            <p className="muted">
              First returned page; full history remains in SQLite. Re-verify
              after new actions.
            </p>
            <div className="table-wrap">
              <table>
                <caption>Simulated recorded decisions and controls</caption>
                <thead>
                  <tr>
                    <th>ID / UTC time</th>
                    <th>Type</th>
                    <th>Actor / tick</th>
                    <th>Rule / facts</th>
                  </tr>
                </thead>
                <tbody>
                  {q.data.items.map((row) => (
                    <tr key={row.id}>
                      <th scope="row">
                        {number(row.id)}
                        <small>{utc(row.ts)}</small>
                      </th>
                      <td>{auditSentence(row)}</td>
                      <td>
                        {row.actor} · {number(row.tick_index)}
                      </td>
                      <td>
                        <details>
                          <summary>Technical details</summary>
                          <pre>
                            {JSON.stringify(row.payload, null, ONE + ONE)}
                          </pre>
                          <small className="hash">{row.hash}</small>
                        </details>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Panel>
    </>
  );
}
