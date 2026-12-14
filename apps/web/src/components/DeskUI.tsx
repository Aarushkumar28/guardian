import { strategyName } from "../language";
import { useEffect, useRef, type ReactNode } from "react";
import { errorText } from "../api/client";
import type { Level, Pair, Usage } from "../api/types";
import { interval, isEmpty, money, number, percent, rho } from "../format";
import { PERCENT, ZERO } from "../constants";

export function Panel({
  title,
  children,
  aside,
}: {
  title: string;
  children: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <section className="panel">
      <div className="panel-heading">
        <h3>{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  );
}
export function LevelChip({ level }: { level: Level | string }) {
  return <span className={`chip ${level}`}>{level.toUpperCase()}</span>;
}
export function Loading() {
  return (
    <div role="status" aria-busy="true" className="state">
      Loading computed data…
    </div>
  );
}
export function Failure({
  error,
  retry,
}: {
  error: unknown;
  retry: () => void;
}) {
  return (
    <div className="state error">
      <p role="alert">{errorText(error)}</p>
      <button onClick={retry}>Retry</button>
    </div>
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="state">{children}</div>;
}
export function ActionError({ error }: { error: unknown }) {
  return error ? (
    <p role="alert" className="notice error">
      {errorText(error)}
    </p>
  ) : null;
}
export function UsageBar({
  id,
  utilisation,
  level,
}: {
  id: string;
  utilisation: number;
  level: string;
}) {
  const value = Number.isFinite(utilisation)
    ? Math.max(ZERO, utilisation * PERCENT)
    : ZERO;
  const maximum = Math.max(PERCENT + PERCENT, value);
  return (
    <div className="usage-meter">
      <div
        role="progressbar"
        aria-label={`${id} risk limit usage`}
        aria-valuemin={ZERO}
        aria-valuemax={maximum}
        aria-valuenow={value}
        className={`usage-track usage-${level}`}
      >
        <span style={{ width: `${(value / maximum) * PERCENT}%` }} />
        <i style={{ left: `${(PERCENT / maximum) * PERCENT}%` }}>Limit</i>
      </div>
      <small>{percent(utilisation)} of limit</small>
    </div>
  );
}
export function UsageTable({
  items,
  levels = true,
}: {
  items: Usage[];
  levels?: boolean;
}) {
  return (
    <div className="table-wrap">
      <table>
        <caption className="sr-only">
          worst-case loss (95%) contribution, USD by strategy
        </caption>
        <thead>
          <tr>
            <th>Strategy</th>
            <th>Used, USD</th>
            <th>Risk limit, USD</th>
            <th>Utilisation</th>
            {levels ? <th>Level</th> : null}
          </tr>
        </thead>
        <tbody>
          {items.map((s) => (
            <tr key={s.id}>
              <th scope="row">{strategyName(s.id)}</th>
              <td>{money(s.used)}</td>
              <td>{money(s.budget)}</td>
              <td>
                <div className="usage">
                  <UsageBar
                    id={s.id}
                    utilisation={s.utilisation}
                    level={s.level ?? "unknown"}
                  />
                </div>
              </td>
              {levels ? (
                <td>
                  {s.level ? <LevelChip level={s.level} /> : <span>N/A</span>}
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function PairTable({
  pairs,
  method,
}: {
  pairs: Pair[];
  method: "empirical" | "structural";
}) {
  if (isEmpty(pairs)) return <Empty>No pairs available.</Empty>;
  return (
    <div className="table-wrap">
      <table>
        <caption>
          {method === "empirical"
            ? "Empirical · complete active-overlap days"
            : "Structural · scenario-based, observed-day n is N/A"}
        </caption>
        <thead>
          <tr>
            <th>Pair</th>
            <th>Move-together score, calm / interval</th>
            <th>Move-together score, stress / interval</th>
            <th>Jump / interval</th>
            <th>n calm / normal / stress</th>
            <th>Confidence</th>
            <th>Reason</th>
          </tr>
        </thead>
        <tbody>
          {pairs.map((p) => (
            <tr key={`${p.a}-${p.b}`}>
              <th scope="row">
                {p.a} / {p.b}
              </th>
              <td>
                {rho(p.rho_calm)}
                <small>
                  {method === "empirical" ? interval(p.rho_calm_ci) : "N/A"}
                </small>
              </td>
              <td>
                {rho(p.rho_stress)}
                <small>
                  {method === "empirical" ? interval(p.rho_stress_ci) : "N/A"}
                </small>
              </td>
              <td>
                {rho(p.jump)}
                <small>
                  {method === "empirical" ? interval(p.jump_ci) : "N/A"}
                </small>
              </td>
              <td>
                {method === "empirical"
                  ? `${number(p.n_calm)} / ${number(p.n_normal)} / ${number(p.n_stress)}`
                  : "N/A"}
              </td>
              <td>
                {method === "structural" ? (
                  <span className="muted">Scenario measure</span>
                ) : p.low_confidence ? (
                  <span className="chip amber">Low confidence</span>
                ) : (
                  <span className="chip green">Eligible</span>
                )}
              </td>
              <td className="reason">{p.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Confirm({
  title,
  children,
  label,
  onConfirm,
  onCancel,
  busy,
}: {
  title: string;
  children: ReactNode;
  label: string;
  onConfirm: () => void;
  onCancel: () => void;
  busy: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    const previous = document.activeElement as HTMLElement | null;
    if (element?.showModal) element.showModal();
    else element?.setAttribute("open", "");
    element?.querySelector<HTMLButtonElement>("button")?.focus();
    return () => {
      element?.close?.();
      previous?.focus();
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onCancel();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && !busy) {
          e.preventDefault();
          onCancel();
        }
      }}
    >
      <h3>{title}</h3>
      {children}
      <div className="actions">
        <button disabled={busy} onClick={onCancel}>
          Cancel
        </button>
        <button className="primary" disabled={busy} onClick={onConfirm}>
          {busy ? "Submitting…" : label}
        </button>
      </div>
    </dialog>
  );
}
export function SignedDelta({
  value,
  digits = ZERO,
}: {
  value: number;
  digits?: number;
}) {
  return (
    <span className={value > ZERO ? "negative" : "positive"}>
      {value > ZERO ? "+" : ""}
      {money(value, digits)}
    </span>
  );
}
