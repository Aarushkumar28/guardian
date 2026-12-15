import { demoApi, displayMoney } from "../api/demo";
import { ApiError } from "../api/client";
import { ScenarioTable } from "../components/ScenarioTable";
import { type FormEvent, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  marketplace,
  MARKET_UI,
  fetchBacktestResult,
  type Result,
  type BookFit,
  type FitIntent,
  type Backtest,
  type BacktestConfig,
  type BacktestInput,
  type MarketData,
  type Metrics,
} from "../api/marketplace";
import { usePaperRisk } from "../api/usePaperRisk";
import { paperApi, PAPER_QUERY } from "../api/paper";
import { ActionError, Failure, Loading } from "../components/DeskUI";
import { EquityCurve } from "../components/EquityCurve";
import { ONE, PERCENT, TIME_UNITS, ZERO } from "../constants";
import { number, utc } from "../format";

const currency = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
const rate = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumFractionDigits: MARKET_UI.percentDigits,
});
const fields: { name: keyof BacktestConfig; label: string; step?: number }[] = [
  { name: "fast", label: "Fast EMA periods" },
  { name: "slow", label: "Slow EMA periods" },
  { name: "lookback", label: "Lookback periods" },
  {
    name: "entry_threshold",
    label: "Entry threshold (%)",
    step: MARKET_UI.hundredth,
  },
  {
    name: "exit_threshold",
    label: "Exit threshold (%)",
    step: MARKET_UI.hundredth,
  },
  {
    name: "deviations",
    label: "Band standard deviations",
    step: MARKET_UI.hundredth,
  },
  {
    name: "initial_capital",
    label: "Initial capital (USD)",
    step: MARKET_UI.hundredth,
  },
  {
    name: "allocation",
    label: "Target allocation (%)",
    step: MARKET_UI.hundredth,
  },
  { name: "fee_bps", label: "Fee (bps per fill)", step: MARKET_UI.hundredth },
  {
    name: "slippage_bps",
    label: "Slippage (bps per fill)",
    step: MARKET_UI.hundredth,
  },
];

function iso(ts: number): string {
  return new Date(ts * TIME_UNITS.millisecondsPerSecond).toISOString();
}

function timestamp(ts: number): string {
  return utc(iso(ts));
}

function percentageField(name: string) {
  return name === "allocation" || name.endsWith("_threshold");
}

function readConfig(form: FormData) {
  const config: Record<string, number> = {};
  for (const { name } of fields) {
    if (form.has(name)) {
      const value = Number(form.get(name));
      config[name] = percentageField(name) ? value / PERCENT : value;
    }
  }
  if (config.fast >= config.slow)
    throw new Error("Fast EMA must be shorter than slow EMA.");
  return config as BacktestConfig;
}

function formInput(form: FormData, datasetId: string): BacktestInput {
  const epoch = (key: string) =>
    Date.parse(`${form.get(key)}Z`) / TIME_UNITS.millisecondsPerSecond;
  const config = readConfig(form);
  const start = epoch("start"),
    end = epoch("end");
  if (!Number.isFinite(start) || !Number.isFinite(end) || start >= end)
    throw new Error("Choose a UTC start before the end.");
  return { dataset_id: datasetId, start, end, config };
}

function metricRows(m: Metrics) {
  const pct = (value: number | null) =>
    value === null ? "Unavailable" : rate.format(value);
  return [
    ["Initial equity", currency.format(m.initial_equity)],
    ["Ending equity", currency.format(m.ending_equity)],
    ["Net P&L", currency.format(m.net_pnl)],
    ["Total return", pct(m.total_return)],
    ["Maximum drawdown", pct(m.max_drawdown)],
    ["Completed trades", number(m.completed_trades)],
    ["Win rate", pct(m.win_rate)],
    ["Transaction costs", currency.format(m.transaction_costs)],
    ["Fees", currency.format(m.fees)],
    ["Slippage and tick rounding", currency.format(m.slippage_cost)],
    ["Realized P&L before fees", currency.format(m.realized_pnl)],
    ["Unrealized P&L", currency.format(m.unrealized_pnl)],
    [
      "Time in market",
      `${number(m.exposure_seconds / MARKET_UI.hourSeconds)} h · ${pct(m.exposure_fraction)}`,
    ],
    ["Return observations", number(m.return_observations)],
    ["Annualized volatility", pct(m.annualized_volatility)],
    ["Sharpe ratio", m.sharpe === null ? "Unavailable" : number(m.sharpe)],
  ];
}

export function BacktestResults({ result }: { result: Result }) {
  const { run, points, trades, fills, stride } = result;
  return (
    <div className="market-results">
      <section className="panel" aria-labelledby="equity-heading">
        <h3 id="equity-heading">Simulated equity</h3>
        <p className="muted">
          {timestamp(run.start)} to {timestamp(run.end)} ·{" "}
          {run.return_frequency} returns
        </p>
        <EquityCurve points={points} />
        {stride > ONE && (
          <p className="muted">
            Chart shows every {stride}th reading and the final value. Metrics
            use the full series.
          </p>
        )}
        <details>
          <summary>Backtest run ID</summary>
          <pre>{run.run_id}</pre>
        </details>
      </section>
      <section className="panel">
        <h3>Performance</h3>
        <dl className="market-metrics">
          {metricRows(run.metrics).map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <p className="muted">
          Funding is excluded. Annualized measures use continuous crypto trading
          and a zero risk-free rate for Sharpe.
        </p>
      </section>
      <section className="panel">
        <h3>Trade history</h3>
        {trades.length === ZERO ? (
          <p>No completed trades in this period.</p>
        ) : (
          <div className="market-table">
            <table>
              <thead>
                <tr>
                  <th>Entry UTC</th>
                  <th>Exit UTC</th>
                  <th>Contracts</th>
                  <th>Entry price</th>
                  <th>Exit price</th>
                  <th>Net P&L</th>
                </tr>
              </thead>
              <tbody>
                {trades.map((t) => (
                  <tr key={t.entry_ts}>
                    <td>{timestamp(t.entry_ts)}</td>
                    <td>{timestamp(t.exit_ts)}</td>
                    <td>{number(t.contracts)}</td>
                    <td>{currency.format(t.entry_price)}</td>
                    <td>{currency.format(t.exit_price)}</td>
                    <td>{currency.format(t.net_pnl)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {fills.length > ZERO && (
          <details>
            <summary>Simulated fills</summary>
            <div className="market-table">
              <table>
                <thead>
                  <tr>
                    <th>Time UTC</th>
                    <th>Side</th>
                    <th>Contracts</th>
                    <th>Fill price</th>
                    <th>Fee</th>
                  </tr>
                </thead>
                <tbody>
                  {fills.map((f) => (
                    <tr key={f.order_id}>
                      <td>{timestamp(f.ts)}</td>
                      <td>{f.side}</td>
                      <td>{number(f.contracts)}</td>
                      <td>{currency.format(f.price)}</td>
                      <td>{currency.format(f.fee)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        )}
      </section>
    </div>
  );
}

function ConfigFields({
  defaults,
  subscription = false,
}: {
  defaults: BacktestConfig;
  subscription?: boolean;
}) {
  return fields
    .filter(
      ({ name }) =>
        name in defaults && (!subscription || name !== "initial_capital"),
    )
    .map(({ name, label, step }) => (
      <label key={name}>
        {label}
        <input
          name={name}
          type="number"
          min={
            name === "fast" || name === "slow" || name === "lookback"
              ? ONE
              : undefined
          }
          step={step ?? ONE}
          defaultValue={
            percentageField(name) ? defaults[name] * PERCENT : defaults[name]
          }
          required
        />
      </label>
    ));
}

const fitStatus = {
  paper_session_required:
    "Start a paper session in My strategies to estimate the risk change.",
  paper_market_waiting:
    "Advance the paper session to get its first finalized price.",
  paper_quote_stale: "Wait for the live feed to refresh its prices.",
  market_not_in_session: "This instrument is missing from the current session.",
  below_minimum_lot:
    "This allocation is below the minimum order size. Increase the capital or target allocation.",
  insufficient_stress_coverage: "The scenario set needs more stress coverage.",
};

function FitChip({ fit }: { fit: BookFit }) {
  if (fit.status !== "estimated")
    return (
      <span className="fit-chip" title={fitStatus[fit.status]}>
        Fit unavailable
      </span>
    );
  const delta = fit.delta_usd;
  return (
    <span className={`fit-chip ${fit.es_after > fit.limit ? "fit-over" : ""}`}>
      {currency.format(Math.abs(delta)) === currency.format(ZERO)
        ? "No change in tail loss"
        : `${delta > ZERO ? "Adds" : "Cuts"} ${currency.format(Math.abs(delta))} tail loss`}
    </span>
  );
}

function useSubscriptionFit(id: string) {
  const risk = usePaperRisk();
  return useQuery({
    queryKey: [...PAPER_QUERY, "subscription-fit", id, risk.data?.snapshot_id],
    queryFn: () => marketplace.subscriptionFit(id),
    enabled: !!risk.data?.snapshot_id && risk.data.execution_mode !== "live_paper",
    staleTime: Infinity,
  });
}

function SubscriptionForm({
  id,
  defaults,
}: {
  id: string;
  defaults: BacktestConfig;
}) {
  const history = useSubscriptionFit(id);
  const display = useQuery({
    queryKey: ["paper-demo", "config"],
    queryFn: demoApi.config,
    retry: false,
  });
  const money = (amount: number) => displayMoney(amount, display.data);
  const fitResult = history.data?.available ? history.data : undefined;
  const [editedCapital, setEditedCapital] = useState<string>();
  const queries = useQueryClient();
  const risk = usePaperRisk();
  const live = risk.data?.execution_mode === "live_paper";
  const [error, setError] = useState<unknown>(null);
  const [validation, setValidation] = useState("");
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());
  const [confirmation, setConfirmation] = useState("");
  const [pending, setPending] = useState(false);
  const [review, setReview] = useState<{ intent: FitIntent; fit: BookFit }>();
  const changedBook = Boolean(
    review &&
    risk.data &&
    (risk.data.snapshot_id !== review.fit.snapshot_id ||
      (review.fit.status === "estimated" && !!risk.data.quote_status)),
  );

  async function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setError(null);
    setValidation("");
    setConfirmation("");
    setReview(undefined);
    let config: BacktestConfig;
    try {
      config = readConfig(form);
    } catch (err) {
      setValidation(
        err instanceof Error ? err.message : "Check strategy parameters.",
      );
      return;
    }
    const intent = {
      strategy_id: id,
      allocated_capital: Number(form.get("capital")),
      config,
    };
    setPending(true);
    try {
      const fit = await marketplace.fit(intent);
      await queries.invalidateQueries({ queryKey: [...PAPER_QUERY, "risk"] });
      setReview({ intent, fit });
    } catch (err) {
      setError(err);
    } finally {
      setPending(false);
    }
  }

  async function subscribe() {
    if (!review?.fit.can_reserve || pending || changedBook || (live && review.fit.status !== "estimated")) return;
    setError(null);
    setPending(true);
    try {
      const created = await paperApi.subscribe({
        ...review.intent,
        request_id: requestId,
      });
      setRequestId(crypto.randomUUID());
      setReview(undefined);
      setConfirmation(
        `${currency.format(created.allocated_capital)} allocated. Open My Strategies to start.`,
      );
      await Promise.all([
        queries.invalidateQueries({ queryKey: PAPER_QUERY }),
        queries.invalidateQueries({ queryKey: ["marketplace"] }),
      ]);
    } catch (err) {
      setError(err);
    } finally {
      setPending(false);
    }
  }
  return (
    <section className="panel" aria-labelledby="subscription-title">
      <h3 id="subscription-title">Preview portfolio impact</h3>
      {history.data && !history.data.available && (
        <p>
          Run matching backtests for this strategy and your subscribed
          strategies to estimate historical fit.
        </p>
      )}
      {fitResult && (
        <div>
          <strong>{fitResult.overlap_verdict}</strong>
          <p>{fitResult.risk_note}</p>
          <p>{fitResult.sizing_note}</p>
          {fitResult.subscribe_capital != null && (
            <p>Suggested paper size {money(fitResult.subscribe_capital)}</p>
          )}
          {fitResult.suggested_capital != null && (
            <p>
              Risk-based maximum {money(fitResult.suggested_capital)} (
              {number(fitResult.suggested_pct ?? ZERO)}% of default). Added loss
              budget: {fitResult.budget_pct}% of portfolio limit.
            </p>
          )}
          <details>
            <summary>Historical strategy risk at default size</summary>
            {fitResult.before_bets != null && fitResult.after_bets != null && (
              <p>
                Effective bets {number(fitResult.before_bets)} of{" "}
                {fitResult.strategy_count} → {number(fitResult.after_bets)} of{" "}
                {fitResult.strategy_count + ONE}
              </p>
            )}
            {Object.entries(fitResult.overlaps ?? {}).map(([name, score]) => (
              <p key={name}>
                Return correlation with {name} {number(score)}
              </p>
            ))}
            <p>
              Subscribed strategy allocations · recorded through{" "}
              {timestamp(fitResult.end)} · simulated two-day tail loss ·{" "}
              {fitResult.days} days · {fitResult.windows} windows ·{" "}
              {fitResult.overlap_observations} hourly returns
            </p>
            {fitResult.standalone_es != null && (
              <p>
                Candidate alone {money(fitResult.standalone_es)} · Current{" "}
                {money(fitResult.before_es!)} · Combined{" "}
                {money(fitResult.after_es!)}
              </p>
            )}
            {fitResult.diversification_benefit != null && (
              <p>
                Diversification benefit{" "}
                {number(PERCENT * fitResult.diversification_benefit)}%
              </p>
            )}
            {fitResult.equal_risk_combined_es != null && (
              <p>
                Equal-risk combined loss{" "}
                {money(fitResult.equal_risk_combined_es)}
                {" · "}Extra loss {money(fitResult.equal_risk_added_es ?? ZERO)}
              </p>
            )}
            {fitResult.recent_after_es != null && (
              <p>
                Recent loss {money(fitResult.recent_before_es ?? ZERO)} →{" "}
                {money(fitResult.recent_after_es)} · {fitResult.recent_windows}{" "}
                windows · {fitResult.recent_observations} hourly returns
              </p>
            )}
            {fitResult.after_bets == null && (
              <>
                <h4>Recorded BTC shock days</h4>
                {fitResult.shock_days?.length ? (
                  <ul>
                    {fitResult.shock_days.map((row) => (
                      <li key={row.day_end}>
                        Day ending {timestamp(row.day_end)} · current strategies{" "}
                        {money(row.current_pnl)}
                        {" · "}candidate {money(row.candidate_pnl)}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p>No complete shared shock days in these recordings.</p>
                )}
              </>
            )}
            <p>Size estimates scale recorded returns proportionally.</p>
            {fitResult.recent_verdict &&
              fitResult.recent_verdict !== fitResult.overlap_verdict && (
                <p>Recent overlap {fitResult.recent_verdict}</p>
              )}
            {fitResult.window_note && <p>{fitResult.window_note}</p>}
            {fitResult.recent_window_note && (
              <p>{fitResult.recent_window_note}</p>
            )}
          </details>
        </div>
      )}

      <form
        onSubmit={(event) => void check(event)}
        onChange={() => {
          setReview(undefined);
          setError(null);
          setConfirmation("");
        }}
      >
        <fieldset disabled={pending} className="market-fieldset">
          <legend>Strategy instance</legend>
          <div className="form-grid">
            <label>
              Paper capital (USD)
              <input
                name="capital"
                type="number"
                min={ONE}
                step={MARKET_UI.hundredth}
                value={
                  editedCapital ??
                  fitResult?.subscribe_capital ??
                  defaults.initial_capital
                }
                onChange={(event) => setEditedCapital(event.target.value)}
                required
              />
            </label>
            <details>
              <summary>Strategy settings</summary>
              <ConfigFields defaults={defaults} subscription />
            </details>
          </div>
          <p className="muted">
            See what a new position at the target size could add to your current
            paper portfolio. Subscribing reserves paper capital. Start the
            strategy separately in My strategies.
          </p>
          <button className="primary" type="submit">
            {review ? "Recheck fit" : "Preview with Guardian"}
          </button>
        </fieldset>
      </form>
      {review && (
        <div className="fit-review">
          <FitChip fit={review.fit} />
          {changedBook && (
            <p role="status">
              Your paper book has changed. Check again before subscribing.
            </p>
          )}
          {!review.fit.can_reserve && (
            <p role="alert">
              That amount exceeds unallocated paper capital (
              {money(review.fit.unallocated)} available).
            </p>
          )}
          {review.fit.status === "estimated" ? (
            <>
              <dl className="market-metrics">
                <div>
                  <dt>Expected tail loss (95%)</dt>
                  <dd>
                    {money(review.fit.es_before)} → {money(review.fit.es_after)}
                  </dd>
                </div>
                <div>
                  <dt>Paper risk limit</dt>
                  <dd>{money(review.fit.limit)}</dd>
                </div>
                <div>
                  <dt>Illustrative position</dt>
                  <dd>
                    {number(review.fit.contracts)} contracts ·{" "}
                    {money(review.fit.notional)}
                  </dd>
                </div>
              </dl>
              <details>
                <summary>Stress scenarios and assumptions</summary>
                {review.fit.stress && <ScenarioTable rows={review.fit.stress} />}
              <p className="muted">
                Same two-day scenarios as Risk Desk. This assumes a fresh long
                entry, regardless of the next signal.
              </p>
              {review.fit.market_as_of != null && (
                <p className="muted">
                  Paper prices as of {timestamp(review.fit.market_as_of)}
                </p>
              )}
              </details>
            </>
          ) : (
            <p>{fitStatus[review.fit.status]}</p>
          )}
          <button
            type="button"
            disabled={pending || changedBook || !review.fit.can_reserve || (live && review.fit.status !== "estimated")}
            onClick={() => void subscribe()}
          >
            {review.fit.status === "estimated"
              ? "Subscribe"
              : "Subscribe without risk estimate"}
          </button>
        </div>
      )}
      {validation && <p role="alert">{validation}</p>}
      {error instanceof ApiError && error.code === "http_404" ? (
        <p role="alert">
          Portfolio preview is unavailable. Try again before subscribing.
        </p>
      ) : (
        error != null && <ActionError error={error} />
      )}
      {confirmation && <p role="status">{confirmation}</p>}
    </section>
  );
}

function BacktestForm({
  dataset,
  strategyId,
  instrument,
  previousRun,
  onCompare,
  defaults,
}: {
  dataset: MarketData;
  strategyId: string;
  instrument: string;
  previousRun?: string;
  onCompare?: (id: string) => void;
  defaults: BacktestConfig;
}) {
  const queries = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const [inputError, setInputError] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [pending, setPending] = useState(false);

  async function loadRun(run: Backtest) {
    setResult(await fetchBacktestResult(run));
  }

  async function inspect(id: string) {
    setPending(true);
    setError(null);
    try {
      await loadRun(await marketplace.summary(id));
    } catch (err) {
      setError(err);
    } finally {
      setPending(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setInputError("");
    setResult(null);
    let input;
    try {
      input = formInput(new FormData(event.currentTarget), dataset.id);
    } catch (err) {
      setInputError(
        err instanceof Error ? err.message : "Check the backtest inputs.",
      );
      return;
    }
    setPending(true);
    try {
      await loadRun(await marketplace.run(strategyId, input));
      await queries.invalidateQueries({ queryKey: ["marketplace"] });
    } catch (err) {
      setError(err);
    } finally {
      setPending(false);
    }
  }

  const start = iso(dataset.request.start).slice(ZERO, MARKET_UI.isoMinuteEnd);
  const end = iso(dataset.finalized_end).slice(ZERO, MARKET_UI.isoMinuteEnd);
  const incomplete =
    dataset.missing.length > ZERO ||
    dataset.validation_failures > ZERO ||
    dataset.expected === ZERO;
  return (
    <>
      <section className="panel">
        <p>{dataset.exchange} · observed historical traded candles</p>
        <p className="muted">
          {number(dataset.observations)} of {number(dataset.expected)} finalized
          candles · retrieved {utc(dataset.retrieved_at)}
        </p>
        <p className="muted">
          {number(dataset.contract.multiplier)} {instrument.replace(/USD$/, "")}{" "}
          per contract · {number(dataset.contract.lot)} contract lot ·{" "}
          {currency.format(dataset.contract.tick)} price tick ·{" "}
          {dataset.contract.settlement} settlement
        </p>
        <details>
          <summary>Dataset identity</summary>
          <pre>{dataset.id}</pre>
        </details>
        {incomplete && (
          <p role="status">
            This dataset has missing or invalid candles. Ingest a complete
            interval to run a backtest.
          </p>
        )}
        <form onSubmit={(event) => void submit(event)}>
          <fieldset
            disabled={pending || incomplete}
            className="market-fieldset"
          >
            <legend>Backtest parameters</legend>
            <div className="form-grid">
              <label>
                Start (UTC)
                <input
                  name="start"
                  type="datetime-local"
                  min={start}
                  max={end}
                  defaultValue={start}
                  required
                />
              </label>
              <label>
                End, exclusive (UTC)
                <input
                  name="end"
                  type="datetime-local"
                  min={start}
                  max={end}
                  defaultValue={end}
                  required
                />
              </label>
              <ConfigFields defaults={defaults} />
            </div>
            <p className="muted">
              Simulated fills use the next candle open with slippage and price
              tick rounding. Fees apply per fill. Positions open at the end are
              marked to the last close. Funding is excluded.
            </p>
            <button type="submit">
              {pending ? "Running backtest…" : "Run backtest"}
            </button>
          </fieldset>
        </form>
        {previousRun && (
          <button
            type="button"
            disabled={pending}
            onClick={() => void inspect(previousRun)}
          >
            Inspect latest backtest
          </button>
        )}
        {inputError && (
          <p role="alert" className="negative">
            {inputError}
          </p>
        )}
        {error != null && <ActionError error={error} />}
      </section>
      {onCompare && (result?.run.run_id || previousRun) && (
        <button
          type="button"
          onClick={() => onCompare(result?.run.run_id ?? previousRun ?? "")}
        >
          Compare in Guardian
        </button>
      )}
      {result && <BacktestResults result={result} />}
    </>
  );
}

function StrategyDetail({
  id,
  onCompare,
}: {
  id: string;
  onCompare?: (id: string) => void;
}) {
  const [selected, setSelected] = useState("");
  const detail = useQuery({
    queryKey: ["marketplace", id],
    queryFn: ({ signal }) => marketplace.detail(id, signal),
  });
  if (detail.isPending) return <Loading />;
  if (detail.error)
    return <Failure error={detail.error} retry={() => void detail.refetch()} />;
  const { strategy, defaults, datasets, backtest } = detail.data;
  const [first] = datasets;
  const dataset = datasets.find((item) => item.id === selected) ?? first;
  return (
    <>
      <section className="panel">
        <p className="eyebrow">Marketplace strategy</p>
        <h3>{strategy.name}</h3>
        <p className="muted">
          {strategy.category} · {strategy.instrument} perpetual ·{" "}
          {strategy.resolution} candles · version {strategy.strategy_version}
        </p>
        <p>
          {strategy.indicator} {strategy.entry} {strategy.exit}
        </p>
        <p className="muted">{strategy.sizing}</p>
        {dataset ? (
          <label className="dataset-select">
            Historical dataset
            <select
              value={dataset.id}
              onChange={(event) => setSelected(event.target.value)}
            >
              {datasets.map((item) => (
                <option key={item.id} value={item.id}>
                  {timestamp(item.request.start)} to{" "}
                  {timestamp(item.finalized_end)} · {item.exchange}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <p role="status">
            No historical {strategy.instrument} dataset is available. Ingest
            finalized candles to run this strategy.
          </p>
        )}
      </section>
      {dataset && (
        <BacktestForm
          key={dataset.id}
          dataset={dataset}
          strategyId={id}
          instrument={strategy.instrument}
          previousRun={backtest?.run_id}
          onCompare={onCompare}
          defaults={defaults}
        />
      )}
      <SubscriptionForm id={id} defaults={defaults} />
    </>
  );
}

export function Marketplace({
  onCompare,
}: {
  onCompare?: (id: string) => void;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const risk = usePaperRisk();
  const live = risk.data?.execution_mode === "live_paper";
  const liveFits = useQuery({
    queryKey: [...PAPER_QUERY, "live-marketplace-fit", risk.data?.snapshot_id, risk.data?.quote_status],
    queryFn: ({ signal }) => marketplace.fits(signal),
    enabled: live,
  });
  const catalog = useQuery({
    queryKey: ["marketplace"],
    queryFn: ({ signal }) => marketplace.catalogue(signal),
  });
  if (selected)
    return (
      <>
        <button type="button" onClick={() => setSelected(null)}>
          Back to marketplace
        </button>
        <StrategyDetail key={selected} id={selected} onCompare={onCompare} />
      </>
    );
  if (catalog.isPending) return <Loading />;
  if (catalog.error)
    return (
      <Failure error={catalog.error} retry={() => void catalog.refetch()} />
    );
  if (live) return (
    <div className="algo-grid live-marketplace-grid">
      {catalog.data.items.map((item) => {
        const fit = liveFits.data?.items[item.strategy_id];
        return (
          <article className="panel" key={item.strategy_id}>
            <small>{item.instrument} · {item.category}</small>
            <h3>{item.name}</h3>
            {item.backtest?.sparkline?.length ? (
              <EquityCurve compact points={item.backtest.sparkline} />
            ) : null}
            {item.backtest && <p className="muted">Backtest {rate.format(item.backtest.total_return)}</p>}
            {fit && <FitChip fit={fit} />}
            <button type="button" onClick={() => setSelected(item.strategy_id)}>Check strategy</button>
          </article>
        );
      })}
    </div>
  );
  return (
    <section className="panel market-table market-directory">
      <div className="market-directory-heading">
        <div>
          <h3>Strategy directory</h3>
          <p className="muted">
            {live
              ? "Live fit estimates what a target-sized entry would add to your current paper book. Backtests are shown separately."
              : "Simulated execution on observed Delta India candles. Fit compares recorded strategy returns with your subscribed strategies."}
          </p>
        </div>
      </div>
      {catalog.data.items.length === ZERO ? (
        <p role="status">No marketplace strategies available.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Algorithm</th>
              <th>Category</th>
              <th>Market</th>
              <th>Backtested equity</th>
              <th>Return</th>
              <th>Max drawdown</th>
              <th>Backtest period (UTC)</th>
              <th>Fit with your book</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            {catalog.data.items.map((item) => (
              <tr key={item.strategy_id}>
                <th scope="row">
                  {item.name}
                  <small>
                    {item.creator ?? "Guardian Research"}
                    {item.subscribed ? " · Subscribed" : ""}
                  </small>
                </th>
                <td>{item.category}</td>
                <td>{item.instrument}</td>
                <td>
                  {item.backtest?.sparkline?.length ? (
                    <EquityCurve compact points={item.backtest.sparkline} />
                  ) : (
                    <span className="muted">No equity series</span>
                  )}
                </td>
                <td>
                  {item.backtest ? (
                    <span
                      className={
                        item.backtest.total_return < ZERO
                          ? "negative"
                          : item.backtest.total_return > ZERO
                            ? "positive"
                            : undefined
                      }
                    >
                      {rate.format(item.backtest.total_return)}
                    </span>
                  ) : (
                    "Run a backtest"
                  )}
                </td>
                <td>
                  {item.backtest
                    ? rate.format(item.backtest.max_drawdown)
                    : "—"}
                </td>
                <td>
                  {item.backtest
                    ? `${iso(item.backtest.start).split("T").shift()} – ${iso(item.backtest.end).split("T").shift()}`
                    : "—"}
                </td>
                <td>
                  <MarketplaceFitCell id={item.strategy_id} />
                </td>
                <td>
                  <button
                    type="button"
                    aria-label={`View strategy ${item.name}`}
                    onClick={() => setSelected(item.strategy_id)}
                  >
                    View strategy
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <a className="market-chart-credit muted" href="/chart-license.txt">
        Lightweight Charts™ license and attribution
      </a>
      <a
        className="market-chart-credit muted"
        href="https://www.tradingview.com/?utm_medium=lwc-link&utm_campaign=lwc-chart"
      >
        Charts by TradingView
      </a>
    </section>
  );
}

function MarketplaceFitCell({ id }: { id: string }) {
  const history = useSubscriptionFit(id);
  if (!history.data?.available)
    return (
      <span>
        {history.isPending ? "Checking history…" : "History unavailable"}
      </span>
    );
  return (
    <>
      <span className="fit-chip">{history.data.overlap_verdict}</span>
      <small>{history.data.risk_note}</small>
    </>
  );
}
