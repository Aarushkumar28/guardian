import { ScenarioTable } from "../components/ScenarioTable";
import { usePaperRisk } from "../api/usePaperRisk";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  paperApi,
  PAPER_QUERY,
  PAPER_UI,
  type ManualCheck,
  type ManualIntent,
} from "../api/paper";
import {
  ActionError,
  Confirm,
  Failure,
  LevelChip,
  Loading,
  Panel,
  SignedDelta,
} from "../components/DeskUI";
import { money, number, percent, utc } from "../format";
import { ONE, TIME_UNITS, ZERO } from "../constants";
const status: Record<string, string> = {
  paper_session_required: "Start a paper session in My Strategies.",
  paper_market_waiting: "Waiting for the session’s first finalized candle.",
  paper_quote_stale:
    "The last live candle is stale. Orders are paused until Delta recovers.",
};

function asOf(ts: number) {
  return utc(new Date(ts * TIME_UNITS.millisecondsPerSecond).toISOString());
}

export function PaperRiskPanel() {
  const query = usePaperRisk();
  if (query.error)
    return <Failure error={query.error} retry={() => void query.refetch()} />;
  if (!query.data) return <Loading />;
  const {
    account,
    report,
    ladder_level,
    market_as_of,
    budget,
    quote_status,
    horizon_days,
    fill_count,
  } = query.data;
  return (
    <Panel
      title="Paper portfolio risk"
      aside={ladder_level && <LevelChip level={ladder_level} />}
    >
      {quote_status && <p role="status">{status[quote_status]}</p>}
      {report && (
        <>
          <div className="risk-lead">
            <span
              className="muted"
              title="Average loss in the worst 5% of 2-day scenarios"
            >
              Expected tail loss (95%)
            </span>
            <strong className="big-number">
              {money(report.es95, PAPER_UI.currencyDigits)}
            </strong>
          </div>
          <details>
            <summary>Risk calculation details</summary>
      <p className="muted">
        Session candle marks · simulated {horizon_days}-day scenarios · funding
        excluded
      </p>
      {market_as_of != null && (
        <p className="muted">
          As of {asOf(market_as_of)} · {number(fill_count)} recorded paper fills
        </p>
      )}
          <dl className="market-metrics">
            <div>
              <dt>Bootstrap range</dt>
              <dd>
                {money(report.ci_low, PAPER_UI.currencyDigits)} to{" "}
                {money(report.ci_high, PAPER_UI.currencyDigits)}
              </dd>
            </div>
            <div>
              <dt>Portfolio risk limit</dt>
              <dd>{money(budget)}</dd>
            </div>
          </dl>
          </details>
          {account.positions.length > ZERO && (
            <section className="portfolio-contributions">
              <h4>Tail loss by strategy</h4>
              <dl className="market-metrics">
                {[
                  ...new Map(
                    account.positions.map((p) => [
                      p.strategy_id === "MANUAL"
                        ? "MANUAL"
                        : p.strategy_instance_id,
                      p.name,
                    ]),
                  ).entries(),
                ].map(([id, name]) => (
                  <div key={id}>
                    <dt>{name}</dt>
                    <dd>
                      {money(
                        report.contributions[id] ?? ZERO,
                        PAPER_UI.currencyDigits,
                      )}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          )}
        </>
      )}
    </Panel>
  );
}

export function PaperTrade({
  initialSymbol = "BTCUSD",
  kill,
  openStrategies,
}: {
  initialSymbol?: ManualIntent["symbol"];
  kill: boolean;
  openStrategies: () => void;
}) {
  const queries = useQueryClient();
  const risk = usePaperRisk();
  const fills = useQuery({
    queryKey: [...PAPER_QUERY, "manual-fills"],
    queryFn: ({ signal }) => paperApi.manualFills(signal),
    refetchInterval: PAPER_UI.riskPollMs,
  });
  const [symbol, setSymbol] = useState<ManualIntent["symbol"]>(initialSymbol);
  const [side, setSide] = useState<ManualIntent["side"]>("buy");
  const [quantity, setQuantity] = useState("1");
  const [checked, setChecked] = useState<{
    intent: ManualIntent;
    quote: ManualCheck;
    key: string;
  }>();
  const [confirm, setConfirm] = useState(false);
  const sequence = useRef(ZERO);
  const preview = useMutation({
    mutationFn: paperApi.manualPreflight,
    onSuccess: (quote, intent, attempt) => {
      if (attempt === sequence.current)
        setChecked({ intent, quote, key: crypto.randomUUID() });
    },
    onMutate: () => ++sequence.current,
  });
  const order = useMutation({
    mutationFn: paperApi.manualOrder,
    onSuccess: async () => {
      setChecked(undefined);
      setConfirm(false);
      await queries.invalidateQueries({ queryKey: PAPER_QUERY });
    },
    onError: () => setConfirm(false),
  });
  const quantityNumber = Number(quantity);
  const quote = risk.data?.quotes[symbol];
  const unavailable =
    kill || !risk.data || risk.isError || risk.data.quote_status != null;
  const stale =
    checked != null && checked.quote.snapshot_id !== risk.data?.snapshot_id;

  function resetCheck() {
    sequence.current++;
    setChecked(undefined);
    preview.reset();
    order.reset();
  }
  function place(override: boolean) {
    if (!checked || unavailable || stale) return;
    order.mutate({
      ...checked.intent,
      snapshot_id: checked.quote.snapshot_id,
      idempotency_key: checked.key,
      confirm_override: override,
    });
  }

  return (
    <>
      <div className="trade-grid paper-desk">
        <div>
          <PaperRiskPanel />
          <Panel title="Recent manual fills">
            {fills.error ? (
              <Failure error={fills.error} retry={() => void fills.refetch()} />
            ) : !fills.data ? (
              <Loading />
            ) : fills.data.items.length ? (
              <ul>
                {fills.data.items.map((fill) => (
                  <li key={fill.id}>
                    {asOf(fill.ts)} · {fill.side} {number(fill.contracts)}{" "}
                    {fill.symbol} at{" "}
                    {money(fill.fill_price, PAPER_UI.currencyDigits)}
                  </li>
                ))}
              </ul>
            ) : (
              <p>No manual fills in the paper account.</p>
            )}
          </Panel>
        </div>
        <div>
          <Panel title="Manual paper order">
            {quote != null && (
              <div className="ticket-price">
                <small>{symbol} · Last finalized close</small>
                <strong>{money(quote, PAPER_UI.currencyDigits)}</strong>
              </div>
            )}
            <p className="muted">
              BTC and ETH perpetuals. Buy or reduce an existing manual position.
            </p>
            {risk.data?.quote_status === "paper_session_required" && (
              <button onClick={openStrategies}>Open My Strategies</button>
            )}
            {kill && (
              <p role="status">Kill switch is on. Manual fills are blocked.</p>
            )}
            <form
              onSubmit={(event) => {
                event.preventDefault();
                resetCheck();
                preview.mutate({ symbol, side, contracts: quantityNumber });
              }}
            >
              <fieldset disabled={order.isPending} className="market-fieldset">
                <legend>Simulated order</legend>
                <label>
                  Instrument{" "}
                  <select
                    value={symbol}
                    onChange={(event) => {
                      resetCheck();
                      setSymbol(event.target.value as ManualIntent["symbol"]);
                    }}
                  >
                    <option value="BTCUSD">BTCUSD perpetual</option>
                    <option value="ETHUSD">ETHUSD perpetual</option>
                  </select>
                </label>
                <label>
                  Side{" "}
                  <select
                    value={side}
                    onChange={(event) => {
                      resetCheck();
                      setSide(event.target.value as ManualIntent["side"]);
                    }}
                  >
                    <option value="buy">Buy</option>
                    <option value="sell">Sell</option>
                  </select>
                </label>
                <label>
                  Contracts{" "}
                  <input
                    type="number"
                    min="1"
                    step="1"
                    required
                    value={quantity}
                    onChange={(event) => {
                      resetCheck();
                      setQuantity(event.target.value);
                    }}
                  />
                </label>
                <button
                  className="primary"
                  disabled={
                    unavailable ||
                    preview.isPending ||
                    !Number.isSafeInteger(quantityNumber) ||
                    quantityNumber < ONE
                  }
                >
                  Check portfolio risk
                </button>
              </fieldset>
            </form>
            <ActionError error={preview.error ?? order.error} />
            {order.data && (
              <p role="status">
                Simulated fill recorded. Portfolio ES95 is now{" "}
                {money(order.data.after_trade_es95, PAPER_UI.currencyDigits)}.
              </p>
            )}
          </Panel>
          {checked && (
            <Panel title="Guardian preflight">
              {checked.quote.order_notional != null && (
                <p>
                  {side === "buy" ? "Buy" : "Sell"} {quantity} contracts ×{" "}
                  {checked.quote.multiplier} units · Estimated notional{" "}
                  {money(checked.quote.order_notional, PAPER_UI.currencyDigits)}{" "}
                  · Manual position after fill{" "}
                  {checked.quote.resulting_contracts} contracts
                </p>
              )}
              <p>
                Expected tail loss (95%){" "}
                {money(checked.quote.es_before, PAPER_UI.currencyDigits)} to{" "}
                {money(checked.quote.es_after, PAPER_UI.currencyDigits)}{" "}
                <SignedDelta
                  value={checked.quote.delta_usd}
                  digits={PAPER_UI.currencyDigits}
                />
              </p>
              {checked.quote.stress && (
                <ScenarioTable rows={checked.quote.stress} />
              )}
              {checked.quote.delta_pct != null && (
                <p>{percent(checked.quote.delta_pct)} change</p>
              )}
              <p>
                Simulated fill price{" "}
                {money(checked.quote.fill_price, PAPER_UI.currencyDigits)} · Fee{" "}
                {money(checked.quote.fee, PAPER_UI.feeDigits)}
              </p>
              {stale && (
                <p role="status">The portfolio changed. Check risk again.</p>
              )}
              <button
                disabled={unavailable || stale || order.isPending}
                onClick={() =>
                  checked.quote.needs_override ? setConfirm(true) : place(false)
                }
              >
                {checked.quote.needs_override
                  ? "Review over-limit order"
                  : "Place paper order"}
              </button>
            </Panel>
          )}
        </div>
      </div>
      {confirm && checked && (
        <Confirm
          title="Place over-limit paper order"
          label="Confirm paper override"
          busy={order.isPending}
          onConfirm={() => place(true)}
          onCancel={() => setConfirm(false)}
        >
          <p>
            Projected expected shortfall exceeds the paper portfolio limit. This
            records a simulated fill.
          </p>
        </Confirm>
      )}
    </>
  );
}
