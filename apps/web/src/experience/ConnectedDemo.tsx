import { useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { ActionError } from "../components/DeskUI";
import { cash } from "./api";
import { DecisionResult, type Decision } from "./DecisionExplorer";

type Status = {
  state: string;
  checked_at: string | null;
  read_endpoints: string[];
};
type Account = {
  verified_at: string;
  orders_enabled: boolean;
  positions: Record<string, number>;
  quotes: Record<string, { mark: number; timestamp: number }>;
  products: Record<
    string,
    {
      multiplier: number;
      tick: number;
      product_id: number;
      position_size_limit: number;
    }
  >;
  balances: {
    asset_symbol: string;
    balance: string;
    available_balance: string;
  }[];
  marketplace_strategies: string[];
};
type Receipt = {
  id: string;
  phase: string;
  intent: { symbol: string; side: string; reduce_only: boolean };
  quantity: number;
  limit_price: string;
  quoted_at: number;
  exchange_id?: number;
  exchange_state?: string;
  filled_contracts?: number;
  position_verified?: boolean;
  decision: Decision;
  submission_error?: string;
  reconciliation_error?: string;
  reconciled_risk?: {
    es95: number;
    position_contracts: number;
    market_as_of: string;
  };
  fills?: { id: string; size: number; price: string }[];
};

async function call<T>(
  path: string,
  token: string,
  body?: unknown,
): Promise<T> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = "Bearer " + token;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch("/api/delta-demo/" + path, {
    cache: "no-store",
    ...(Object.keys(headers).length ? { headers } : {}),
    ...(body !== undefined
      ? { method: "POST", body: JSON.stringify(body) }
      : {}),
  });
  const data = await response.json();
  if (!response.ok)
    throw new ApiError(data.code ?? "request_failed", response.status);
  return data as T;
}

export function DeltaDemoStatus() {
  const [token, setToken] = useState("");
  const check = useMutation({
    mutationFn: () => call<Status>("connection", token),
  });
  const account = useMutation({
    mutationFn: async () => ({
      snapshot: await call<Account>("account", token),
      orders: await call<Receipt[]>("orders", token),
    }),
    onSuccess: (data) => {
      setReceipt(
        data.orders.find((order) =>
          ["reserved", "unconfirmed", "working"].includes(order.phase),
        ) ?? data.orders.find((order) => order.phase === "reconciled"),
      );
    },
  });
  const [receipt, setReceipt] = useState<Receipt>();
  const [source, setSource] = useState("manual");
  const review = useMutation({
    mutationFn: (form: FormData) =>
      call<Receipt>("orders/review", token, {
        symbol: form.get("symbol"),
        side: form.get("side"),
        contracts: Number(form.get("contracts")),
        loss_limit: Number(form.get("loss_limit")),
        concentration_limit: Number(form.get("concentration_limit")),
        reduce_only: form.get("reduce_only") === "on",
        strategy_id:
          source === "custom"
            ? form.get("strategy_id")
            : source === "manual"
              ? null
              : source,
        strategy_version:
          source === "custom" ? form.get("strategy_version") : null,
      }),
    onSuccess: setReceipt,
  });
  const act = useMutation({
    mutationFn: ({
      id,
      action,
    }: {
      id: string;
      action: "approve" | "reconcile" | "cancel";
    }) =>
      call<Receipt>(
        "orders/" + id + "/" + action,
        token,
        action === "reconcile" ? {} : { approved: true },
      ),
    onSuccess: setReceipt,
  });
  const snapshot = account.data?.snapshot;
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!snapshot && !receipt) return;
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(timer);
  }, [snapshot, receipt]);
  const stale =
    snapshot &&
    Object.values(snapshot.quotes).some((quote) => now - quote.timestamp > 30);
  const working =
    receipt && ["reserved", "unconfirmed", "working"].includes(receipt.phase);
  const pending = act.isPending || account.isPending || review.isPending;
  const state = check.data;
  return (
    <div className="guardian-stack connected-demo">
      <section className="glass-panel v4-stack">
        <h1>Testnet trading</h1>
        <p>
          Delta India testnet · {snapshot ? "Account connected" : "Connect your account to view positions and review orders."}
        </p>
        <details open={!snapshot}>
          <summary>Account connection</summary>
        <div className="g-controls">
          <label>
            Presenter access
            <input
              autoComplete="off"
              type="password"
              value={token}
              disabled={pending || check.isPending}
              onChange={(event) => {
                setToken(event.target.value);
                setReceipt(undefined);
                account.reset();
                check.reset();
                review.reset();
                act.reset();
              }}
            />
          </label>
          <button onClick={() => check.mutate()} disabled={check.isPending}>
            {check.isPending ? "Checking Delta…" : "Verify testnet access"}
          </button>
          <button disabled={!token || pending} onClick={() => account.mutate()}>
            Refresh account and market
          </button>
        </div>
        </details>
        {snapshot && <button disabled={pending} onClick={() => account.mutate()}>Refresh account</button>}
        <ActionError error={check.error ?? account.error} />
        {state && (
          <p role="status">
            {state.state === "verified"
              ? "Verified reads: " +
                state.read_endpoints.join(", ") +
                " · " +
                state.checked_at
              : {
                  disabled: "Testnet reads are disabled on this server.",
                  unconfigured:
                    "Configure the server-side testnet credentials.",
                  unverified: "Delta testnet access could not be verified.",
                }[state.state]}
          </p>
        )}
      </section>
      {snapshot && (
        <>
          <div className="v4-grid">
            <section className="g-panel v4-stack">
              <h2>Account and positions</h2>
              <details><summary>Account timestamp</summary><small>{snapshot.verified_at}</small></details>
              {stale && (
                <p role="status">
                  The displayed marks are older than 30 seconds. Refresh the
                  account for current marks. Guardian independently checks
                  freshness when reviewing and approving orders.
                </p>
              )}
              {snapshot.balances.map((row) => (
                <p key={row.asset_symbol}>
                  {row.asset_symbol} · {row.available_balance} available /{" "}
                  {row.balance} total
                </p>
              ))}
              {!snapshot.balances.length && <p>No balances returned.</p>}
              {!Object.values(snapshot.positions).some((size) => size !== 0) && <p>No open positions.</p>}
              {Object.entries(snapshot.positions).map(([symbol, size]) => (
                <div key={symbol}>
                  <strong>
                    {symbol} · {size} contracts
                  </strong>
                  <p>
                    Mark {cash(snapshot.quotes[symbol].mark)} ·{" "}
                    {new Date(
                      snapshot.quotes[symbol].timestamp * 1000,
                    ).toLocaleTimeString()}
                  </p>
                  <small>
                    Product {snapshot.products[symbol].product_id} · multiplier{" "}
                    {snapshot.products[symbol].multiplier} · tick{" "}
                    {snapshot.products[symbol].tick}
                  </small>
                </div>
              ))}
              {!snapshot.orders_enabled && (
                <p>Testnet order submission is disabled on this server.</p>
              )}
            </section>
            <form
              className="g-panel v4-stack"
              onSubmit={(event) => {
                event.preventDefault();
                review.mutate(new FormData(event.currentTarget));
              }}
              onChange={() => {
                if (receipt?.phase === "quoted") setReceipt(undefined);
              }}
            >
              <h2>Review an order</h2>
              <fieldset
                className="controls-grid"
                disabled={pending || !!working}
              >
                <label>
                  Signal source
                  <select
                    value={source}
                    onChange={(event) => setSource(event.target.value)}
                  >
                    <option value="manual">Manual</option>
                    {snapshot.marketplace_strategies.map((id) => (
                      <option key={id}>{id}</option>
                    ))}
                    <option value="custom">Saved custom rule</option>
                  </select>
                </label>
                {source === "custom" && (
                  <>
                    <label>
                      Published custom ID
                      <input name="strategy_id" required maxLength={80} />
                    </label>
                    <label>
                      Published version
                      <input name="strategy_version" required maxLength={30} />
                    </label>
                  </>
                )}
                <label>
                  Instrument
                  <select name="symbol">
                    <option>BTCUSD</option>
                    <option>ETHUSD</option>
                  </select>
                </label>
                <label>
                  Side
                  <select name="side">
                    <option value="buy">Buy</option>
                    <option value="sell">Sell</option>
                  </select>
                </label>
                <label>
                  Contracts
                  <input
                    name="contracts"
                    defaultValue={1}
                    type="number"
                    min={1}
                    max={1_000_000}
                    step={1}
                    required
                  />
                </label>
                <details className="v8-order-limits">
                  <summary>Risk limits</summary>
                <label>
                  Modeled tail-loss limit (USD)
                  <input
                    name="loss_limit"
                    defaultValue={2500}
                    type="number"
                    min={0.01}
                    step={0.01}
                    required
                  />
                </label>
                <label>
                  Asset concentration limit (%)
                  <input
                    name="concentration_limit"
                    defaultValue={100}
                    type="number"
                    min={0.01}
                    max={100}
                    step={0.01}
                    required
                  />
                </label>
                </details>
                <label>
                  <input type="checkbox" name="reduce_only" /> Reduce only
                </label>
              </fieldset>
              <button className="action" disabled={pending || !!working}>
                Review with Guardian
              </button>
              <ActionError error={review.error} />
            </form>
          </div>
          {receipt && (
            <div className="v4-grid">
              <DecisionResult result={receipt.decision} connected />
              <section className="g-panel v4-stack" aria-live="polite">
                <h3>Testnet order</h3>
                <p>
                  {receipt.intent.symbol} · {receipt.intent.side} ·{" "}
                  {receipt.quantity} contracts at limit {receipt.limit_price}
                </p>
                <p>
                  Journal {receipt.phase}
                  {receipt.exchange_state &&
                    " · Exchange " + receipt.exchange_state}
                </p>
                {receipt.filled_contracts != null && (
                  <p>
                    {receipt.filled_contracts} contracts reported filled by
                    Delta
                  </p>
                )}
                {receipt.position_verified === false && (
                  <p>
                    Waiting for the signed position to match the order fills.
                  </p>
                )}
                {(receipt.submission_error || receipt.reconciliation_error) && (
                  <p>
                    {receipt.reconciliation_error ?? receipt.submission_error}
                  </p>
                )}
                {receipt.reconciled_risk && (
                  <p>
                    {receipt.reconciled_risk.position_contracts} reconciled
                    contracts · Modeled expected shortfall{" "}
                    {cash(receipt.reconciled_risk.es95)}
                  </p>
                )}
                <details>
                  <summary>Execution details</summary>
                {receipt.exchange_id != null && (
                  <p>Exchange order {receipt.exchange_id}</p>
                )}
                {receipt.fills?.map((fill) => (
                  <p key={fill.id}>
                    Exchange fill {fill.id} · {fill.size} at {fill.price}
                  </p>
                ))}
                <small>Client order ID {receipt.id}</small>
                </details>
                {receipt.phase === "quoted" &&
                  receipt.quantity > 0 &&
                  snapshot.orders_enabled && (
                    <button
                      className="action"
                      disabled={pending || now - receipt.quoted_at > 60}
                      onClick={() =>
                        act.mutate({ id: receipt.id, action: "approve" })
                      }
                    >
                      Approve {receipt.quantity} contracts on India testnet
                    </button>
                  )}
                {working && (
                  <>
                    <button
                      disabled={pending}
                      onClick={() =>
                        act.mutate({ id: receipt.id, action: "reconcile" })
                      }
                    >
                      Reconcile order and position
                    </button>
                    {receipt.exchange_state !== "closed" &&
                      receipt.exchange_state !== "cancelled" &&
                      snapshot.orders_enabled && (
                        <button
                          disabled={pending}
                          onClick={() =>
                            act.mutate({ id: receipt.id, action: "cancel" })
                          }
                        >
                          Cancel testnet order
                        </button>
                      )}
                  </>
                )}
                <ActionError error={act.error} />
              </section>
            </div>
          )}
        </>
      )}
    </div>
  );
}
