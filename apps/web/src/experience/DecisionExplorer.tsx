import { useMutation } from "@tanstack/react-query";
import { request } from "../api/client";
import { ActionError } from "../components/DeskUI";
import { cash } from "./api";

type Metrics = {
  es95: number;
  gross_exposure: number;
  net_exposure: number;
  same_direction_exposure: number;
  max_asset_concentration: number;
  shock_pnl: number;
  estimated_cost: number;
};
export type Decision = {
  snapshot_id: string;
  market_as_of: string;
  decision: "ALLOW" | "RESIZE" | "BLOCK";
  requested_contracts: number;
  eligible_contracts: number;
  explanation: string;
  reason_codes: string[];
  constraints: { loss_limit: number; concentration_limit: number; lot: number };
  before: Metrics;
  requested: Metrics;
  projected: Metrics;
};

export function DecisionExplorer({ live = false }: { live?: boolean }) {
  const quote = useMutation({
    mutationFn: (form: FormData) =>
      request<Decision>("/decision-explorer", {
        symbol: form.get("symbol"),
        ...Object.fromEntries(
          [
            "contracts",
            "existing_contracts",
            "loss_limit",
            "concentration_limit",
            "shock",
          ].map((name) => [name, Number(form.get(name))]),
        ),
      }),
  });
  const result = quote.data;
  return (
    <section
      className="guardian-stack decision-explorer"
      aria-label="Guardian Decision Explorer"
    >
      <div className="g-insight">
        <h2>Check a strategy order</h2>
        <p>
          Test a hypothetical buy against your {live ? "live-market" : "replay"}{" "}
          paper portfolio. Sandbox changes stay outside your account.
        </p>
      </div>
      <div className="v4-grid">
        <form
          className="g-panel v4-stack"
          onSubmit={(event) => {
            event.preventDefault();
            quote.mutate(new FormData(event.currentTarget));
          }}
          onChange={() => {
            if (quote.data) quote.reset();
          }}
        >
          <h3>Order and risk limits</h3>
          <fieldset disabled={quote.isPending}>
            <label>
              Instrument{" "}
              <select name="symbol">
                <option>BTCUSD</option>
                <option>ETHUSD</option>
              </select>
            </label>
            <div className="controls-grid">
              {(
                [
                  ["contracts", "Buy contracts", 1, 1, 1_000_000, 1],
                  [
                    "existing_contracts",
                    "Extra sandbox contracts",
                    0,
                    -1_000_000,
                    1_000_000,
                    1,
                  ],
                  [
                    "loss_limit",
                    "Modeled tail-loss limit (USD)",
                    2500,
                    0.01,
                    1_000_000_000,
                    0.01,
                  ],
                  [
                    "concentration_limit",
                    "Maximum per asset (%)",
                    100,
                    0.01,
                    100,
                    0.01,
                  ],
                  [
                    "shock",
                    "Simultaneous market move (%)",
                    -10,
                    -99,
                    100,
                    0.01,
                  ],
                ] as const
              ).map(([name, label, value, min, max, step]) => (
                <label key={name}>
                  {label}
                  <input
                    name={name}
                    type="number"
                    defaultValue={value}
                    min={min}
                    max={max}
                    step={step}
                    required
                  />
                </label>
              ))}
            </div>
          </fieldset>
          <button className="action" disabled={quote.isPending}>
            {quote.isPending ? "Calculating…" : "Calculate decision"}
          </button>
          <ActionError error={quote.error} />
        </form>
        {result ? (
          <DecisionResult result={result} />
        ) : (
          <section className="risk-context" aria-live="polite">
            <p>
              Calculate a decision to compare tail loss, exposure and the
              selected shock.
            </p>
          </section>
        )}
      </div>
    </section>
  );
}

export function DecisionResult({
  result,
  connected = false,
}: {
  result: Decision;
  connected?: boolean;
}) {
  const limit = result.constraints.loss_limit;
  const projected = result.projected.es95 + result.projected.estimated_cost;
  const budget = (value: number) => Math.round((100 * value) / limit);
  const chartMax = Math.max(limit, result.before.es95, projected);
  return (
    <section
      className="decision-result"
      data-decision={result.decision}
      aria-live="polite"
    >
      <small>
        {connected ? "India testnet · Modeled risk" : "Paper sandbox"}
      </small>
      <h3>{result.decision}</h3>
      <p>{result.explanation}</p>
      {result.before.es95 > limit && (
        <p className="decision-warning">
          The existing portfolio already exceeds its modeled tail-loss limit.
          {result.decision === "BLOCK" &&
            " Blocking this order leaves the existing risk in place."}
        </p>
      )}
      <div className="decision-comparison">
        <div>
          <span>Requested</span>
          <strong>{result.requested_contracts.toLocaleString()}</strong>
        </div>
        <div>
          <span>Eligible contracts</span>
          <strong>{result.eligible_contracts.toLocaleString()}</strong>
        </div>
      </div>
      <meter
        aria-label="Eligible contracts out of requested"
        min={0}
        max={result.requested_contracts}
        value={result.eligible_contracts}
      />
      <div className="decision-risk">
        <h4>Expected shortfall (95%)</h4>
        <div>
          <span>Existing</span>
          <strong>{cash(result.before.es95)}</strong>
        </div>
        <meter
          aria-label="Existing expected shortfall"
          max={chartMax}
          value={result.before.es95}
        />
        <div>
          <span>Projected</span>
          <strong>{cash(result.projected.es95)}</strong>
        </div>
        <meter
          aria-label="Projected expected shortfall"
          max={chartMax}
          value={result.projected.es95}
        />
        <small>
          {budget(result.before.es95)}% → {budget(projected)}% of {cash(limit)}{" "}
          modeled budget. Projected usage includes estimated costs.
        </small>
      </div>
      <dl>
        <dt>Existing exposure in the order direction</dt>
        <dd>{cash(result.requested.same_direction_exposure)}</dd>
        <dt>Estimated eligible-order costs</dt>
        <dd>{cash(result.projected.estimated_cost)}</dd>
      </dl>
      <details>
        <summary>Technical details</summary>
        <dl>
          <dt>Requested-order expected shortfall</dt>
          <dd>{cash(result.requested.es95)}</dd>
          <dt>Projected gross / net exposure</dt>
          <dd>
            {cash(result.projected.gross_exposure)} /{" "}
            {cash(result.projected.net_exposure)}
          </dd>
          <dt>Largest asset</dt>
          <dd>{result.projected.max_asset_concentration.toFixed(1)}%</dd>
          <dt>Shock P&amp;L</dt>
          <dd>
            {cash(result.before.shock_pnl)} → {cash(result.projected.shock_pnl)}
          </dd>
          <dt>Reason codes</dt>
          <dd>{result.reason_codes.join(", ")}</dd>
        </dl>
        <p>
          Expected shortfall uses the average of the worst 5% of shared modeled
          scenarios. The limit is a model input. Actual losses can exceed it.
        </p>
        <p>{result.market_as_of}</p>
        <p className="snapshot-reference">{result.snapshot_id}</p>
      </details>
    </section>
  );
}
