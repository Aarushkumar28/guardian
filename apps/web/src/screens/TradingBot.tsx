import { type FormEvent, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  botApi,
  BOT_UI,
  type BotConfig,
  type BotDraft,
  type Condition,
  type IndicatorKind,
  type Operator,
  type Validation,
} from "../api/tradingBot";
import { paperApi, PAPER_QUERY } from "../api/paper";
import { intelligence } from "../api/intelligence";
import {
  MARKET_UI,
  marketplace,
  fetchBacktestResult,
  type BookFit,
  type Result,
} from "../api/marketplace";
import { ActionError, Failure, Loading } from "../components/DeskUI";
import { ONE, PERCENT, TIME_UNITS, ZERO } from "../constants";
import { money, number } from "../format";
import { usePaperRisk } from "../api/usePaperRisk";
import { BacktestResults } from "./Marketplace";

const kinds: IndicatorKind[] = [
  "close",
  "ema",
  "sma",
  "rsi",
  "momentum",
  "bollinger",
];
const operators: Operator[] = [
  "crosses_above",
  "crosses_below",
  "above",
  "below",
];

function RuleInput({
  label,
  rule,
  config,
  change,
}: {
  label: string;
  rule: Condition;
  config: BotConfig;
  change: (rule: Condition) => void;
}) {
  const [first] = config.indicators;
  return (
    <fieldset className="market-fieldset">
      <legend>{label}</legend>
      <div className="form-grid">
        <label>
          {label} indicator
          <select
            value={rule.left}
            onChange={(e) => change({ ...rule, left: e.target.value })}
          >
            {config.indicators.map((i, idx) => (
              <option key={idx} value={i.id}>
                {i.id}
              </option>
            ))}
          </select>
        </label>
        <label>
          {label} operator
          <select
            value={rule.operator}
            onChange={(e) =>
              change({ ...rule, operator: e.target.value as Operator })
            }
          >
            {operators.map((op) => (
              <option key={op} value={op}>
                {op.replace("_", " ")}
              </option>
            ))}
          </select>
        </label>
        <label>
          {label} comparison
          <select
            aria-label={`${label} comparison type`}
            value={typeof rule.right === "number" ? "threshold" : "indicator"}
            onChange={(e) =>
              change({
                ...rule,
                right:
                  e.target.value === "threshold" ? ZERO : (first?.id ?? ""),
              })
            }
          >
            <option value="threshold">Threshold</option>
            <option value="indicator">Another indicator</option>
          </select>
        </label>
        {typeof rule.right === "number" ? (
          <label>
            {label} threshold
            <input
              type="number"
              step="any"
              value={rule.right}
              onChange={(e) =>
                change({ ...rule, right: Number(e.target.value) })
              }
            />
          </label>
        ) : (
          <label>
            {label} comparison indicator
            <select
              value={rule.right}
              onChange={(e) => change({ ...rule, right: e.target.value })}
            >
              {config.indicators.map((i, idx) => (
                <option key={idx} value={i.id}>
                  {i.id}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <p className="muted">
        {rule.left} {rule.operator.replace("_", " ")} {rule.right}
      </p>
    </fieldset>
  );
}

function Builder({
  config,
  change,
  variants,
  busy,
}: {
  config: BotConfig;
  change: (config: BotConfig) => void;
  variants: Record<string, BotConfig>;
  busy: boolean;
}) {
  const updateIndicator = (
    index: number,
    update: Partial<BotConfig["indicators"][number]>,
  ) =>
    change({
      ...config,
      indicators: config.indicators.map((item, idx) =>
        idx === index ? { ...item, ...update } : item,
      ),
    });
  return (
    <fieldset disabled={busy} className="market-fieldset">
      <legend>Strategy configuration</legend>
      <div className="form-grid">
        <label>
          Template
          <select value="" onChange={(e) => change(variants[e.target.value])}>
            <option value="" disabled>
              Load an editable template
            </option>
            {Object.keys(variants).map((key) => (
              <option key={key} value={key}>
                {key.toUpperCase()}
              </option>
            ))}
          </select>
        </label>
        <label>
          Strategy name
          <input
            value={config.name}
            maxLength={BOT_UI.nameLength}
            onChange={(e) => change({ ...config, name: e.target.value })}
          />
        </label>
        <label>
          Instrument
          <select
            value={config.instrument}
            onChange={(e) =>
              change({
                ...config,
                instrument: e.target.value as BotConfig["instrument"],
              })
            }
          >
            <option>BTCUSD</option>
            <option>ETHUSD</option>
          </select>
        </label>
        <label>
          Evaluation interval
          <select value={config.timeframe} disabled>
            <option>5m</option>
          </select>
        </label>
        <label className="bot-description">
          Description
          <textarea
            value={config.description}
            maxLength={BOT_UI.descriptionLength}
            onChange={(e) => change({ ...config, description: e.target.value })}
          />
        </label>
      </div>
      <h4>Indicators</h4>
      {config.indicators.map((item, index) => (
        <div className="bot-indicator" key={index}>
          <label>
            Indicator ID
            <input
              value={item.id}
              onChange={(e) => {
                const id = e.target.value;
                const replace = (rule: Condition) => ({
                  ...rule,
                  left: rule.left === item.id ? id : rule.left,
                  right: rule.right === item.id ? id : rule.right,
                });
                change({
                  ...config,
                  indicators: config.indicators.map((i, position) =>
                    position === index ? { ...i, id } : i,
                  ),
                  entry: replace(config.entry),
                  exit: replace(config.exit),
                });
              }}
            />
          </label>
          <label>
            Indicator type
            <select
              value={item.kind}
              onChange={(e) => {
                const kind = e.target.value as IndicatorKind;
                updateIndicator(index, {
                  kind,
                  period:
                    kind === "close"
                      ? null
                      : (item.period ?? BOT_UI.defaultPeriod),
                  band: kind === "bollinger" ? "lower" : null,
                  deviations:
                    kind === "bollinger" ? BOT_UI.defaultDeviations : null,
                });
              }}
            >
              {kinds.map((kind) => (
                <option key={kind} value={kind}>
                  {kind}
                </option>
              ))}
            </select>
          </label>
          {item.kind !== "close" && (
            <label>
              Lookback
              <input
                type="number"
                min={ONE}
                value={item.period ?? ""}
                onChange={(e) =>
                  updateIndicator(index, { period: Number(e.target.value) })
                }
              />
            </label>
          )}
          {item.kind === "bollinger" && (
            <>
              <label>
                Band
                <select
                  value={item.band ?? "lower"}
                  onChange={(e) =>
                    updateIndicator(index, {
                      band: e.target.value as "lower" | "middle" | "upper",
                    })
                  }
                >
                  <option>lower</option>
                  <option>middle</option>
                  <option>upper</option>
                </select>
              </label>
              <label>
                Standard deviations
                <input
                  type="number"
                  min={MARKET_UI.hundredth}
                  step={MARKET_UI.hundredth}
                  value={item.deviations ?? ""}
                  onChange={(e) =>
                    updateIndicator(index, {
                      deviations: Number(e.target.value),
                    })
                  }
                />
              </label>
            </>
          )}
          <button
            type="button"
            disabled={config.indicators.length <= ONE}
            onClick={() =>
              change({
                ...config,
                indicators: config.indicators.filter((_, i) => i !== index),
              })
            }
          >
            Remove
          </button>
        </div>
      ))}
      <button
        type="button"
        disabled={config.indicators.length >= BOT_UI.indicatorLimit}
        onClick={() => {
          const id = Array.from(
            { length: BOT_UI.indicatorLimit },
            (_, i) => `indicator_${i + ONE}`,
          ).find((name) => !config.indicators.some((item) => item.id === name));
          if (id)
            change({
              ...config,
              indicators: [
                ...config.indicators,
                { id, kind: "close", period: null },
              ],
            });
        }}
      >
        Add indicator
      </button>
      <div className="form-grid bot-rules">
        <RuleInput
          label="Entry"
          rule={config.entry}
          config={config}
          change={(entry) => change({ ...config, entry })}
        />
        <RuleInput
          label="Exit"
          rule={config.exit}
          config={config}
          change={(exit) => change({ ...config, exit })}
        />
      </div>
      <fieldset className="market-fieldset">
        <legend>Position sizing</legend>
        <div className="form-grid">
          <label>
            Initial backtest capital (USD)
            <input
              type="number"
              min={BOT_UI.minCash}
              value={config.execution.initial_capital}
              onChange={(e) =>
                change({
                  ...config,
                  execution: {
                    ...config.execution,
                    initial_capital: Number(e.target.value),
                  },
                })
              }
            />
          </label>
          <label>
            Target allocation (%)
            <input
              type="number"
              min={ONE}
              max={PERCENT}
              value={config.execution.allocation * PERCENT}
              onChange={(e) =>
                change({
                  ...config,
                  execution: {
                    ...config.execution,
                    allocation: Number(e.target.value) / PERCENT,
                  },
                })
              }
            />
          </label>
        </div>
        <details>
          <summary>Execution assumptions</summary>
          <div className="form-grid">
            <label>
              Fee (bps)
              <input
                type="number"
                min={ZERO}
                value={config.execution.fee_bps}
                onChange={(e) =>
                  change({
                    ...config,
                    execution: {
                      ...config.execution,
                      fee_bps: Number(e.target.value),
                    },
                  })
                }
              />
            </label>
            <label>
              Slippage (bps)
              <input
                type="number"
                min={ZERO}
                value={config.execution.slippage_bps}
                onChange={(e) =>
                  change({
                    ...config,
                    execution: {
                      ...config.execution,
                      slippage_bps: Number(e.target.value),
                    },
                  })
                }
              />
            </label>
          </div>
          <p>
            Long-only, next-open simulated fills. Funding excluded. Momentum
            thresholds use decimals, so a threshold of 0.01 means 1%.
          </p>
        </details>
      </fieldset>
    </fieldset>
  );
}

function startInput(ts: number) {
  return new Date(ts * TIME_UNITS.millisecondsPerSecond)
    .toISOString()
    .slice(ZERO, MARKET_UI.isoMinuteEnd);
}

function VersionWork({
  bot,
  version,
  onCompare,
}: {
  bot: BotDraft;
  version: string;
  onCompare: (id: string) => void;
}) {
  const key = bot.strategy_id;
  const [selected, setSelected] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [activated, setActivated] = useState(false);
  const [livePreview, setLivePreview] = useState<{ capital: number; fit: BookFit }>();
  const risk = usePaperRisk();
  const live = risk.data?.execution_mode === "live_paper";
  const previewCurrent = livePreview?.fit.snapshot_id === risk.data?.snapshot_id && !risk.data?.quote_status;
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());
  const queries = useQueryClient();
  const datasets = useQuery({
    queryKey: ["bot", key, version, "datasets"],
    queryFn: ({ signal }) => botApi.datasets(key, version, signal),
  });
  const session = useQuery({
    queryKey: [...PAPER_QUERY, "session"],
    queryFn: ({ signal }) => paperApi.session(signal),
  });
  const past = useQuery({
    queryKey: ["intelligence", "eligible", "backtest"],
    queryFn: ({ signal }) => intelligence.eligible("backtest", signal),
  });
  const items = datasets.data?.items ?? [];
  const [first] = items;
  const dataset = items.find((item) => item.id === selected) ?? first;
  const prior = past.data?.items.find(
    (item) => item.strategy_id === key && item.version === version,
  );
  const fit = useQuery({
    queryKey: [
      "bot",
      "historical-fit",
      key,
      version,
      result?.run.run_id,
      prior?.id,
    ],
    queryFn: () => marketplace.subscriptionFit(key, version),
    enabled: !!(result || prior),
  });
  const published = bot.versions.find(
    (item) => item.strategy_version === version,
  );
  async function task(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  function backtest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!dataset) return;
    const values = new FormData(event.currentTarget);
    const epoch = (field: string) =>
      Date.parse(`${values.get(field)}Z`) / TIME_UNITS.millisecondsPerSecond;
    void task(async () => {
      setResult(
        await fetchBacktestResult(
          await botApi.run(key, version, {
            dataset_id: dataset.id,
            start: epoch("start"),
            end: epoch("end"),
          }),
        ),
      );
      await queries.invalidateQueries({
        queryKey: ["intelligence", "eligible", "backtest"],
      });
    });
  }
  function activate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const sessionId = session.data?.id;
    if (!sessionId) return;
    const capital = Number(new FormData(event.currentTarget).get("capital"));
    void task(async () => {
      if (live && (!previewCurrent || livePreview?.capital !== capital)) {
        setLivePreview({ capital, fit: await botApi.fit(key, version, capital) });
        return;
      }
      if (live && (livePreview?.fit.status !== "estimated" || !livePreview.fit.can_reserve)) return;
      await botApi.activate(key, version, {
        allocated_capital: capital,
        session_id: sessionId,
        request_id: requestId,
      });
      setRequestId(crypto.randomUUID());
      setActivated(true);
      await queries.invalidateQueries({ queryKey: PAPER_QUERY });
      await queries.invalidateQueries({
        queryKey: ["intelligence", "eligible", "paper"],
      });
    });
  }
  return (
    <>
      <section className="panel">
        <h3>
          {published?.name} · Version {version}
        </h3>
        <p className="muted">
          Validated custom definition · observed historical candles · simulated
          execution
        </p>
        {datasets.error && (
          <Failure
            error={datasets.error}
            retry={() => void datasets.refetch()}
          />
        )}
        {dataset && (
          <form onSubmit={backtest}>
            <fieldset disabled={busy} className="market-fieldset">
              <legend>Historical backtest</legend>
              <details>
                <summary>Backtest dates and data</summary>
              <div className="form-grid">
                <label>
                  Historical dataset
                  <select
                    value={dataset.id}
                    onChange={(e) => setSelected(e.target.value)}
                  >
                    {items.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.exchange} · {item.observations} candles
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Start (UTC)
                  <input
                    key={`${dataset.id}-start`}
                    type="datetime-local"
                    name="start"
                    defaultValue={startInput(dataset.request.start)}
                    required
                  />
                </label>
                <label>
                  End, exclusive (UTC)
                  <input
                    key={`${dataset.id}-end`}
                    type="datetime-local"
                    name="end"
                    defaultValue={startInput(dataset.finalized_end)}
                    required
                  />
                </label>
              </div>
              </details>
              <button>Run backtest</button>
            </fieldset>
          </form>
        )}
        {!dataset && datasets.isSuccess && (
          <p>No suitable finalized dataset.</p>
        )}
        {prior && !result && (
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void task(async () =>
                setResult(
                  await fetchBacktestResult(
                    await marketplace.summary(prior.id),
                  ),
                ),
              )
            }
          >
            Inspect latest backtest
          </button>
        )}
        {(result || prior) && (
          <button
            type="button"
            onClick={() => onCompare(result?.run.run_id ?? prior?.id ?? "")}
          >
            Compare in Guardian
          </button>
        )}
        <hr />
        <h4>How this changes your risk</h4>
        {live ? (
          <p>Preview a target-sized entry against your live paper portfolio. Your rules determine when an entry actually happens.</p>
        ) : fit.data?.available ? (
          <>
            <p>
              {fit.data.overlap_verdict} · {fit.data.risk_note}
            </p>
            <details>
              <summary>Compare with your algorithms</summary>
              {Object.entries(fit.data.overlaps).map(([name, score]) => (
                <p key={name}>
                  {name} · {number(score)}
                </p>
              ))}
              <p>
                Effective bets {number(fit.data.before_bets)} →{" "}
                {number(fit.data.after_bets)}
              </p>
            </details>
          </>
        ) : (
          <p>
            Backtest this version over the same history as your other algorithms
            to check its fit.
          </p>
        )}
        <form onSubmit={activate}>
          <fieldset
            disabled={busy || !session.data?.id}
            className="market-fieldset"
          >
            <legend>Activate paper trading</legend>
            <label>
              Paper capital (USD)
              <input
                name="capital"
                onChange={() => setLivePreview(undefined)}
                type="number"
                min={BOT_UI.minCash}
                defaultValue={
                  fit.data?.subscribe_capital ??
                  published?.configuration.execution.initial_capital
                }
                required
              />
            </label>
            <button>{live && !(previewCurrent && livePreview?.fit.status === "estimated") ? "Preview with Guardian" : "Activate in current session"}</button>
            {livePreview && (
              <p role="status">
                {!previewCurrent ? "Refresh the preview at the current market close."
                  : livePreview.fit.status !== "estimated" ? "Guardian needs a fresh market and a valid paper allocation."
                  : `Estimated two-day loss ${money(livePreview.fit.es_before)} to ${money(livePreview.fit.es_after)}.${livePreview.fit.can_reserve ? "" : " Insufficient paper capital."}`}
              </p>
            )}
          </fieldset>
        </form>
        {!session.data?.id && (
          <p className="muted">Create a paper session in My Strategies.</p>
        )}
        {activated && (
          <p role="status">
            Strategy activated. View execution in My Strategies.
          </p>
        )}
        <ActionError error={error} />
      </section>
      {result && <BacktestResults result={result} />}
    </>
  );
}

export function TradingBot({ onCompare }: { onCompare: (id: string) => void }) {
  const [config, setConfig] = useState<BotConfig | null>(null);
  const [selected, setSelected] = useState<BotDraft | null>(null);
  const [version, setVersion] = useState("");
  const [validation, setValidation] = useState<Validation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const queries = useQueryClient();
  const bots = useQuery({
    queryKey: ["bot", "list"],
    queryFn: ({ signal }) => botApi.list(signal),
  });
  const templates = useQuery({
    queryKey: ["bot", "templates"],
    queryFn: ({ signal }) => botApi.templates(signal),
  });
  const variants = templates.data?.templates;
  async function apply(action: "draft" | "validate" | "publish") {
    if (!config) return;
    setBusy(true);
    setError(null);
    try {
      if (action === "validate") {
        setValidation(await botApi.validate(config));
        return;
      }
      const draft = await botApi.save(selected?.strategy_id ?? null, config);
      setSelected(draft);
      if (action === "publish") {
        const reply = await botApi.publish(draft.strategy_id);
        setValidation(reply);
        if (reply.definition) {
          setSelected({
            ...draft,
            versions: [
              reply.definition,
              ...draft.versions.filter(
                (v) =>
                  v.strategy_version !== reply.definition?.strategy_version,
              ),
            ],
          });
          setVersion(reply.definition.strategy_version);
        }
      }
      await queries.invalidateQueries({ queryKey: ["bot", "list"] });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  if (bots.isPending || templates.isPending) return <Loading />;
  if (bots.error || templates.error)
    return (
      <Failure
        error={bots.error ?? templates.error}
        retry={() => {
          void bots.refetch();
          void templates.refetch();
        }}
      />
    );
  return (
    <>
      <section className="panel">
        <h3>Custom algorithms</h3>
        <div className="paper-controls">
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setSelected(null);
              setConfig(variants?.ema ?? null);
              setVersion("");
              setValidation(null);
            }}
          >
            Create algorithm
          </button>
          {bots.data?.items.map((item) => (
            <button
              key={item.strategy_id}
              type="button"
              disabled={busy}
              onClick={() => {
                setSelected(item);
                setConfig(item.draft);
                setVersion(
                  item.versions.find(() => true)?.strategy_version ?? "",
                );
                setValidation(null);
              }}
            >
              {item.draft.name || "Untitled draft"} ·{" "}
              {item.versions.length ? "Validated versions" : "Draft"}
            </button>
          ))}
        </div>
      </section>
      {config && variants && (
        <section className="panel">
          <h3>{selected ? "Edit draft" : "New algorithm"}</h3>
          <Builder
            config={config}
            variants={variants}
            busy={busy}
            change={(next) => {
              setConfig(next);
              setValidation(null);
            }}
          />
          <div className="paper-controls">
            <button
              type="button"
              disabled={busy}
              onClick={() => void apply("draft")}
            >
              Save draft
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void apply("validate")}
            >
              Validate rules
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void apply("publish")}
            >
              Save validated version
            </button>
          </div>
          {validation?.valid && (
            <p role="status">
              Validated · warm-up {validation.warmup_bars} candles
            </p>
          )}
          {validation && !validation.valid && (
            <ul role="alert">
              {validation.errors.map((issue, index) => (
                <li key={index}>
                  {issue.field} · {issue.message}
                </li>
              ))}
            </ul>
          )}
          <ActionError error={error} />
        </section>
      )}
      {selected && Boolean(selected.versions.length) && (
        <section className="panel">
          <label>
            Published version
            <select
              value={version}
              onChange={(e) => setVersion(e.target.value)}
            >
              {selected.versions.map((item) => (
                <option key={item.strategy_version}>
                  {item.strategy_version}
                </option>
              ))}
            </select>
          </label>
        </section>
      )}
      {selected && version && (
        <VersionWork
          key={`${selected.strategy_id}-${version}`}
          bot={selected}
          version={version}
          onCompare={onCompare}
        />
      )}
    </>
  );
}
