import { StrategyMark } from "./StrategyMark";
import { RuleHistory } from "./RuleHistory";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  botApi,
  type BotConfig,
  type Condition,
  type Operator,
} from "../api/tradingBot";
import { ActionError } from "../components/DeskUI";
import { Spark } from "./MarketCanvas";
import {
  assetName,
  cash,
  experience,
  pct,
  useFrame,
  type Listing,
} from "./api";

type Candidate = {
  id: string;
  version?: string;
  config: Record<string, number>;
};
type Review = {
  candidate: Candidate;
  fit: Awaited<ReturnType<typeof experience.fit>>;
  capital: number;
  key: string;
  resume: boolean;
};
function Activate({
  capital,
  prepare,
  locked,
  done,
}: {
  capital: number;
  prepare: () => Promise<Candidate>;
  locked: boolean;
  done: () => void;
}) {
  const frame = useFrame((f) => ({
    state: f.state,
    count: f.instances.length,
  }));
  const cache = useQueryClient();
  const [review, setReview] = useState<Review>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function confirm(r: Review) {
    await experience.activate({
      strategy_id: r.candidate.id,
      version: r.candidate.version,
      capital: r.capital,
      config: r.candidate.config,
      snapshot_id: r.fit.snapshot_id,
      request_id: r.key,
    });
    if (r.resume) await experience.control("play");
    await cache.invalidateQueries({ queryKey: ["experience"] });
    done();
  }
  async function submit() {
    setBusy(true);
    setError(null);
    try {
      if (review) {
        await confirm(review);
        return;
      }
      const candidate = await prepare();
      const resume = frame.data?.state === "playing";
      await experience.control("pause");
      const fit = await experience.fit({
        strategy_id: candidate.id,
        version: candidate.version,
        capital,
        config: candidate.config,
      });
      const r = { candidate, fit, capital, key: crypto.randomUUID(), resume };
      setReview(r);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="activation">
      {review && (
        <div className="preview-note">
          <strong>Guardian preview · market paused</strong>
          <p>
            {review.fit.status === "estimated"
              ? `Estimated two-day tail loss ${cash(review.fit.es_before)} → ${cash(review.fit.es_after)} at target exposure.`
              : `Estimate unavailable · ${review.fit.status.replaceAll("_", " ")}.`}
          </p>
          {review.fit.status === "estimated" && review.fit.composition && (
            <div className="g-two">
              {Object.entries(review.fit.composition).map(([label, assets]) => {
                const gross = Object.values(assets).reduce(
                  (sum, v) => sum + Math.abs(v),
                  0,
                );
                const btc = gross ? Math.abs(assets.BTCUSD ?? 0) / gross : 0;
                return (
                  <div key={label}>
                    <strong>
                      {label === "current"
                        ? "Current exposure"
                        : "If target entry fills"}
                    </strong>
                    <div
                      className="exposure-ring g-fit-ring"
                      style={{
                        background: gross
                          ? `conic-gradient(#008b78 0 ${btc}turn,#609ff5 ${btc}turn 1turn)`
                          : undefined,
                      }}
                    >
                      <div>{cash(gross)}</div>
                    </div>
                    <small>
                      {Object.entries(assets)
                        .map(
                          ([symbol, value]) =>
                            `${assetName(symbol)} ${gross ? pct(Math.abs(value) / gross) : "—"} · ${cash(value)} net`,
                        )
                        .join(" / ") || "Flat"}
                    </small>
                  </div>
                );
              })}
            </div>
          )}
          {review.fit.status === "estimated" && (
            <p>
              The preview assumes a target-sized long entry. Activation starts
              rule evaluation.
            </p>
          )}
          {review.fit.hourly_volatility?.after != null && (
            <p>
              Historical hourly volatility{" "}
              {review.fit.hourly_volatility.before == null
                ? "—"
                : pct(review.fit.hourly_volatility.before)}{" "}
              → {pct(review.fit.hourly_volatility.after)} ·{" "}
              {review.fit.hourly_volatility.count} hours. Strategies only, with
              unallocated capital held as cash.
            </p>
          )}
          {review.fit.status === "estimated" && review.fit.stress && (
            <details>
              <summary>Stress scenarios</summary>
              {review.fit.stress.map((row) => (
                <p key={row.label}>
                  {row.label} · {cash(row.pnl_before)} → {cash(row.pnl_after)}{" "}
                  P&L
                </p>
              ))}
            </details>
          )}
          {!!review.fit.historical_relationships?.length && (
            <details>
              <summary>Historical relationships</summary>
              {review.fit.historical_relationships.map((r, i) => (
                <p key={r.name + i}>
                  {r.name} · {r.value?.toFixed(2) ?? "Unavailable"} · {r.count}{" "}
                  paired hourly backtest returns
                </p>
              ))}
            </details>
          )}
          {!review.fit.can_reserve && (
            <p>Allocation exceeds available paper capital.</p>
          )}
          <button
            onClick={() => {
              setReview(undefined);
              setError(null);
            }}
          >
            Edit or refresh preview
          </button>
        </div>
      )}
      <button
        className="action"
        disabled={
          locked ||
          busy ||
          !Number.isFinite(capital) ||
          capital < 1 ||
          (review != null &&
            (!review.fit.can_reserve ||
              review.fit.status !== "estimated" ||
              review.capital !== capital))
        }
        onClick={() => void submit()}
      >
        {busy
          ? "Checking…"
          : review
            ? "Activate paper strategy"
            : frame.data?.count
              ? "Pause & preview with Guardian"
              : "Preview paper strategy"}
      </button>
      <ActionError error={error} />
    </div>
  );
}
function CapitalSlider({
  value,
  onChange,
}: {
  value: number;
  onChange: (value: number) => void;
}) {
  const available = useFrame((f) => f.account.unallocated).data ?? 0;
  const max = Math.max(1, Math.floor(available));
  return (
    <label>
      Adjust capital · {cash(available)} available
      <input
        type="range"
        min="1"
        max={max}
        value={Math.min(value || 1, max)}
        onChange={(e) => onChange(e.target.valueAsNumber)}
      />
    </label>
  );
}
function ListingDetail({
  item,
  done,
  locked,
}: {
  item: Listing;
  done: () => void;
  locked: boolean;
}) {
  const [capital, setCapital] = useState(item.defaults.initial_capital);
  const [config, setConfig] = useState<Record<string, number>>(
    Object.fromEntries(
      Object.entries(item.defaults).filter(([k]) => k !== "initial_capital"),
    ),
  );
  return (
    <section className="setup-card">
      <div className="v5-config">
        <small>
          {item.category} · {item.symbol}
        </small>
        <h2>
          <StrategyMark id={item.id} />
          {item.name}
        </h2>
        <p>{item.description}</p>
        <label>
          Paper capital (USD)
          <input
            type="number"
            min="1"
            value={capital}
            onChange={(e) => setCapital(e.target.valueAsNumber)}
          />
        </label>
        <CapitalSlider value={capital} onChange={setCapital} />
        <details>
          <summary>Advanced parameters</summary>
          <div className="controls-grid">
            {Object.entries(config).map(([k, v]) => (
              <label key={k}>
                {(
                  {
                    fee_bps: "Fee per fill (basis points)",
                    slippage_bps: "Slippage per fill (basis points)",
                    lookback: "Lookback (five-minute candles)",
                    entry_threshold: "Entry return threshold (fraction)",
                    exit_threshold: "Exit return threshold (fraction)",
                    allocation: "Maximum capital fraction",
                    fast_period: "Fast EMA period",
                    slow_period: "Slow EMA period",
                  } as Record<string, string>
                )[k] ?? k.replaceAll("_", " ")}
                <input
                  type="number"
                  step="any"
                  value={v}
                  onChange={(e) =>
                    setConfig({ ...config, [k]: e.target.valueAsNumber })
                  }
                />
              </label>
            ))}
          </div>
        </details>
      </div>
      <div>
        <figure className="listed-history">
          <figcaption>
            Simulated backtest equity · default configuration
          </figcaption>
          <Spark values={item.spark.map((p) => p.equity)} />
        </figure>
        <h3>Portfolio preview</h3>
        <p>
          Activation reserves capital. The strategy waits for its entry rule
          before opening a position.
        </p>
        <Activate
          key={JSON.stringify([capital, config])}
          capital={capital}
          prepare={async () => ({ id: item.id, config })}
          done={done}
          locked={locked}
        />
      </div>
    </section>
  );
}
export function StrategyShelf({
  done,
  locked,
}: {
  done: () => void;
  locked: boolean;
}) {
  const list = useQuery({
    queryKey: ["experience", "catalog"],
    queryFn: experience.catalog,
    staleTime: Infinity,
  });
  const [selected, select] = useState<Listing>();
  if (selected)
    return (
      <>
        <button onClick={() => select(undefined)}>← Marketplace</button>
        <ListingDetail item={selected} done={done} locked={locked} />
      </>
    );
  return (
    <>
      <h1>
        Explore <em>strategies.</em>
      </h1>
      <div className="strategy-shelf">
        {list.data?.items.map((item) => (
          <article key={item.id} className="listed-strategy">
            <small>
              {assetName(item.symbol)} · {item.category}
            </small>
            <h2>
              <StrategyMark id={item.id} />
              {item.name}
            </h2>
            <Spark values={item.spark.map((p) => p.equity)} />
            <small>
              {pct(item.return)} return
              {item.max_drawdown != null && (
                <> · {pct(item.max_drawdown)} max drawdown</>
              )}{" "}
              · prior 7-day paper backtest
            </small>
            <p>{item.description}</p>
            <button onClick={() => select(item)}>Select strategy ↗</button>
          </article>
        ))}
      </div>
      {list.isPending && <p>Loading session backtests…</p>}
      <ActionError error={list.error} />
    </>
  );
}
function Rule({
  label,
  value,
  config,
  onChange,
}: {
  label: string;
  value: Condition;
  config: BotConfig;
  onChange: (v: Condition) => void;
}) {
  return (
    <div className="rule-row">
      <b>{label}</b>
      <select
        aria-label={label + " indicator"}
        value={value.left}
        onChange={(e) => onChange({ ...value, left: e.target.value })}
      >
        {config.indicators.map((i) => (
          <option key={i.id}>{i.id}</option>
        ))}
      </select>
      <select
        aria-label={label + " condition"}
        value={value.operator}
        onChange={(e) =>
          onChange({ ...value, operator: e.target.value as Operator })
        }
      >
        {["crosses_above", "crosses_below", "above", "below"].map((op) => (
          <option key={op} value={op}>
            {op.replace("_", " ")}
          </option>
        ))}
      </select>
      {typeof value.right === "number" ? (
        <input
          aria-label={label + " threshold"}
          type="number"
          step="any"
          value={value.right}
          onChange={(e) =>
            onChange({ ...value, right: e.target.valueAsNumber })
          }
        />
      ) : (
        <select
          aria-label={label + " reference"}
          value={value.right}
          onChange={(e) => onChange({ ...value, right: e.target.value })}
        >
          {config.indicators.map((i) => (
            <option key={i.id}>{i.id}</option>
          ))}
        </select>
      )}
    </div>
  );
}
export function BotStudio({
  done,
  locked,
}: {
  done: () => void;
  locked: boolean;
}) {
  const templates = useQuery({
    queryKey: ["bot", "templates"],
    queryFn: () => botApi.templates(),
    staleTime: Infinity,
  });
  const [edited, edit] = useState<BotConfig>();
  const [template, pick] = useState("rsi");
  const config = edited ?? templates.data?.templates[template];
  if (!config)
    return (
      <>
        {templates.isPending ? (
          "Loading templates…"
        ) : (
          <ActionError error={templates.error} />
        )}
      </>
    );
  async function prepare() {
    if (!config) throw new Error("Choose a rule");
    const validation = await botApi.validate(config);
    if (!validation.valid)
      throw new Error(validation.errors.map((e) => e.message).join(" "));
    const draft = await botApi.save(null, config);
    const published = await botApi.publish(draft.strategy_id);
    if (!published.definition) throw new Error("Publication failed");
    return {
      id: draft.strategy_id,
      version: published.definition.strategy_version,
      config: {},
    };
  }
  return (
    <>
      <h1>
        Build your <em>bot.</em>
      </h1>
      <div className="studio">
        <section>
          <h2>
            <small>01</small> Choose a tradable asset
          </h2>
          <div className="segmented">
            {(["BTCUSD", "ETHUSD"] as const).map((symbol) => (
              <button
                key={symbol}
                aria-pressed={symbol === config.instrument}
                onClick={() => edit({ ...config, instrument: symbol })}
              >
                {assetName(symbol)}
              </button>
            ))}
          </div>
          <label>
            Bot name
            <input
              value={config.name}
              onChange={(e) => edit({ ...config, name: e.target.value })}
            />
          </label>
        </section>
        <section>
          <h2>
            <small>02</small> Connect your rules
          </h2>
          <label>
            Rule template
            <select
              value={template}
              onChange={(e) => {
                pick(e.target.value);
                edit({
                  ...templates.data!.templates[e.target.value],
                  instrument: config.instrument,
                });
              }}
            >
              {Object.keys(templates.data!.templates).map((t) => (
                <option key={t} value={t}>
                  {t.toUpperCase()}
                </option>
              ))}
            </select>
          </label>
          <Rule
            label="Buy"
            config={config}
            value={config.entry}
            onChange={(entry) => edit({ ...config, entry })}
          />
          <Rule
            label="Sell"
            config={config}
            value={config.exit}
            onChange={(exit) => edit({ ...config, exit })}
          />
          <ol className="v5-logic">
            {[config.entry, config.exit].map((r, i) => (
              <li key={i}>
                <small>{i ? "Exit" : "Entry"}</small>
                <strong>
                  {r.left} {r.operator.replaceAll("_", " ")} {String(r.right)}
                </strong>
              </li>
            ))}
          </ol>
          <RuleHistory config={config} />
          <details>
            <summary>Indicator periods and fill costs</summary>
            {config.indicators.map(
              (i, idx) =>
                i.period !== null && (
                  <label key={i.id}>
                    {i.id} period
                    <input
                      type="number"
                      min="2"
                      value={i.period}
                      onChange={(e) =>
                        edit({
                          ...config,
                          indicators: config.indicators.map((x, j) =>
                            idx === j
                              ? { ...x, period: e.target.valueAsNumber }
                              : x,
                          ),
                        })
                      }
                    />
                  </label>
                ),
            )}
            {(["fee_bps", "slippage_bps"] as const).map((k) => (
              <label key={k}>
                {(
                  {
                    fee_bps: "Fee per fill (basis points)",
                    slippage_bps: "Slippage per fill (basis points)",
                    lookback: "Lookback (five-minute candles)",
                    entry_threshold: "Entry return threshold (fraction)",
                    exit_threshold: "Exit return threshold (fraction)",
                    allocation: "Maximum capital fraction",
                    fast_period: "Fast EMA period",
                    slow_period: "Slow EMA period",
                  } as Record<string, string>
                )[k] ?? k.replaceAll("_", " ")}
                <input
                  type="number"
                  value={config.execution[k]}
                  onChange={(e) =>
                    edit({
                      ...config,
                      execution: {
                        ...config.execution,
                        [k]: e.target.valueAsNumber,
                      },
                    })
                  }
                />
              </label>
            ))}
          </details>
        </section>
        <section>
          <h2>
            <small>03</small> Size & activate
          </h2>
          <label>
            Paper capital (USD)
            <input
              type="number"
              min="1"
              value={config.execution.initial_capital}
              onChange={(e) =>
                edit({
                  ...config,
                  execution: {
                    ...config.execution,
                    initial_capital: e.target.valueAsNumber,
                  },
                })
              }
            />
          </label>
          <label>
            Maximum entry allocation · {pct(config.execution.allocation)}
            <input
              type="range"
              min="1"
              max="100"
              value={config.execution.allocation * 100}
              onChange={(e) =>
                edit({
                  ...config,
                  execution: {
                    ...config.execution,
                    allocation: e.target.valueAsNumber / 100,
                  },
                })
              }
            />
          </label>
          <CapitalSlider
            value={config.execution.initial_capital}
            onChange={(value) =>
              edit({
                ...config,
                execution: { ...config.execution, initial_capital: value },
              })
            }
          />
          <Activate
            key={JSON.stringify(config)}
            capital={config.execution.initial_capital}
            prepare={prepare}
            done={done}
            locked={locked}
          />
        </section>
      </div>
    </>
  );
}
