import { useRef, useState, type CSSProperties } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  intelligence,
  INTELLIGENCE_UI as UI,
  type AnalysisInput,
  type Candidate,
  type Coefficient,
  type CompareSeed,
  type Exposure,
  type Frequency,
  type Method,
  type Mode,
  type Pair,
} from "../api/intelligence";
import { ComparisonChart } from "../components/ComparisonChart";
import { Failure, Loading } from "../components/DeskUI";
import { CHART_COLORS, ONE, TIME_UNITS, ZERO } from "../constants";
import { number, rho, utc } from "../format";

const currency = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
const pct = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumFractionDigits: ONE,
});
const modes: Record<Mode, string> = {
  backtest: "Historical Backtest Comparison",
  paper: "Historical Paper Session Comparison",
  live: "Live Paper Session Comparison",
  asset: "Observed Asset Returns",
};
const frequencyLabel: Record<Frequency, string> = {
  "5m": "Five minutes",
  "1h": "Hourly",
  "1d": "Daily",
};
const reasons: Record<string, string> = {
  insufficient:
    "Insufficient return history for a reliable correlation estimate.",
  constant:
    "Correlation is undefined because at least one return series is constant.",
  incompatible_market_session: "Select instances in the same paper session.",
  incompatible_dataset:
    "Select compatible historical snapshots for the same instrument.",
  incompatible_execution_assumptions:
    "Select runs with the same fee, slippage and execution assumptions.",
  invalid: "The return observations failed validation.",
};

function timestamp(ts: number | null | undefined) {
  return ts == null
    ? "—"
    : utc(new Date(ts * TIME_UNITS.millisecondsPerSecond).toISOString());
}

function candidateLabel(item: Candidate) {
  return `${item.name} · ${item.source}${item.version ? ` · v${item.version}` : ""} · ${item.instrument}`;
}

function runLabel(item: Candidate) {
  return `${candidateLabel(item)} · ${timestamp(item.end)} · ${number(item.available)} observations · ${item.id.slice(ZERO, UI.shortId)}`;
}

function stat(c: Coefficient) {
  return c.value == null ? "Unavailable" : rho(c.value);
}

function ExposureEvidence({ value }: { value: Exposure }) {
  if (!value.available)
    return (
      <p className="muted">Position overlap is unavailable for this pair.</p>
    );
  return (
    <div>
      <p>
        Common marked time {number(value.observations)} five-minute observations
        · position marks as of {timestamp(value.as_of)}
      </p>
      <dl className="market-metrics">
        <div>
          <dt>Shared instruments</dt>
          <dd>{value.shared_instruments?.join(", ") || "None"}</dd>
        </div>
        <div>
          <dt>Time both invested</dt>
          <dd>{number((value.simultaneous_seconds ?? ZERO) / UI.hours)} h</dd>
        </div>
        <div>
          <dt>Time invested, A / B</dt>
          <dd>
            {value.exposed_seconds
              ?.map((v) => `${number(v / UI.hours)} h`)
              .join(" / ")}
          </dd>
        </div>
        <div>
          <dt>Simultaneous loss intervals</dt>
          <dd>{number(value.simultaneous_losses)}</dd>
        </div>
        <div>
          <dt>Same direction observations</dt>
          <dd>{number(value.same_direction_observations)}</dd>
        </div>
        <div>
          <dt>Direction, A / B</dt>
          <dd>{value.direction?.join(" / ")}</dd>
        </div>
        <div>
          <dt>Signed notional, A / B</dt>
          <dd>
            {value.signed_notional?.map((v) => currency.format(v)).join(" / ")}
          </dd>
        </div>
        <div>
          <dt>Notional / equity, A / B</dt>
          <dd>
            {value.notional_to_equity
              ?.map((v) => (v == null ? "—" : pct.format(v)))
              .join(" / ")}
          </dd>
        </div>
        <div>
          <dt>Gross exposure by underlying</dt>
          <dd>
            {Object.entries(value.underlying_gross_share ?? {})
              .map(([symbol, weight]) => `${symbol} ${pct.format(weight)}`)
              .join(" · ")}
          </dd>
        </div>
      </dl>
    </div>
  );
}

function PairPanel({ pair, method }: { pair: Pair; method: Method }) {
  const [a, b] = pair.strategies;
  const chosen = pair[method];
  return (
    <>
      <section className="panel">
        <h3>Pairwise relationship</h3>
        <p>
          {a.name} · {a.source} / {b.name} · {b.source}
        </p>
        <dl className="market-metrics">
          <div>
            <dt>Pearson</dt>
            <dd>{stat(pair.pearson)}</dd>
          </div>
          <div>
            <dt>Spearman</dt>
            <dd>{stat(pair.spearman)}</dd>
          </div>
          <div>
            <dt>Aligned observations</dt>
            <dd>
              {number(pair.count)} / {number(pair.expected)}
            </dd>
          </div>
          <div>
            <dt>Minimum required</dt>
            <dd>{number(pair.required)}</dd>
          </div>
          <div>
            <dt>Coverage</dt>
            <dd>{pair.coverage == null ? "—" : pct.format(pair.coverage)}</dd>
          </div>
          <div>
            <dt>Return frequency</dt>
            <dd>{frequencyLabel[pair.frequency]}</dd>
          </div>
        </dl>
        <p className="muted">
          Actual coverage {timestamp(pair.start)} to {timestamp(pair.end)}
        </p>
        {chosen.reason && (
          <p role="status">
            {reasons[chosen.reason] ??
              "The selected comparison is unavailable."}
            {chosen.reason === "insufficient" &&
              (pair.mode === "paper" || pair.mode === "live") &&
              " Try Historical Backtest Comparison."}
          </p>
        )}
      </section>
      {Boolean(pair.normalized_equity.length) && (
        <section className="panel">
          <h3>
            {pair.mode === "asset"
              ? "Rebased market prices"
              : "Rebased strategy equity"}
          </h3>
          <p className="muted">
            Both series start at 100. Correlation uses aligned periodic returns.
          </p>
          <ComparisonChart
            label="Rebased comparison curves"
            series={[
              {
                label: a.name,
                color: CHART_COLORS.primary,
                points: pair.normalized_equity.map((p) => ({
                  ts: p.ts,
                  value: p.left,
                })),
              },
              {
                label: b.name,
                color: CHART_COLORS.secondary,
                points: pair.normalized_equity.map((p) => ({
                  ts: p.ts,
                  value: p.right,
                })),
              },
            ]}
          />
        </section>
      )}
      <section className="panel">
        <h3>Rolling {method === "pearson" ? "Pearson" : "Spearman"}</h3>
        <p className="muted">
          {number(pair.rolling_window)} consecutive aligned observations per
          trailing window.
        </p>
        {pair.rolling.some(([, v]) => v !== null) ? (
          <ComparisonChart
            label="Rolling correlation"
            series={[
              {
                label: "Rolling correlation",
                color: CHART_COLORS.secondary,
                points: pair.rolling.map(([ts, value]) => ({ ts, value })),
              },
            ]}
          />
        ) : (
          <p>No eligible rolling windows.</p>
        )}
      </section>
      {pair.mode !== "asset" && (
        <section className="panel">
          <h3>Economic exposure overlap</h3>
          <ExposureEvidence value={pair.exposure} />
        </section>
      )}
    </>
  );
}

export function Intelligence({ seed }: { seed?: CompareSeed }) {
  const [mode, setMode] = useState<Mode>(seed?.mode ?? "backtest");
  const [freq, setFreq] = useState<Frequency>("1h");
  const [days, setDays] = useState<number | null>(UI.defaultDays);
  const [method, setMethod] = useState<Method>("pearson");
  const [window, setWindow] = useState<number | null>(null);
  const [pair, setPair] = useState<string[]>(
    seed ? [seed.id, seed.otherId ?? ""] : [],
  );
  const [matrixIds, setMatrixIds] = useState<string[] | null>(null);
  const [matrixOpen, setMatrixOpen] = useState(false);
  const pairLocation = useRef<HTMLDivElement>(null);
  const candidates = useQuery({
    queryKey: ["intelligence", "eligible", mode],
    queryFn: ({ signal }) => intelligence.eligible(mode, signal),
  });
  const items = candidates.data?.items ?? [];
  const windows =
    freq === "5m"
      ? UI.rolling5m
      : freq === "1d"
        ? UI.rollingDaily
        : UI.rollingHourly;
  const [defaultWindow] = windows;
  const first =
    items.find((c) => c.id === pair[ZERO]) ?? items.find(() => true);
  const second =
    items.find((c) => c.id === pair[ONE]) ??
    items.find((c) => c.id !== first?.id);
  const selected =
    matrixIds ?? items.slice(ZERO, UI.matrixDefault).map((item) => item.id);
  const args: AnalysisInput = {
    mode,
    frequency: freq,
    days,
    method,
    rolling_window: window ?? defaultWindow,
    ids: first && second ? [first.id, second.id] : [],
  };
  const matrixInput = { ...args, ids: selected };
  const query = useQuery({
    queryKey: ["intelligence", "pair", args],
    enabled: args.ids.length === UI.pairSize,
    queryFn: ({ signal }) => intelligence.pair(args, signal),
  });
  const matrix = useQuery({
    queryKey: ["intelligence", "matrix", matrixInput],
    enabled: matrixOpen && selected.length >= UI.pairSize,
    queryFn: ({ signal }) => intelligence.matrix(matrixInput, signal),
  });
  function changeSelection(which: number, id: string) {
    setPair(which === ZERO ? [id, second?.id ?? ""] : [first?.id ?? "", id]);
  }
  return (
    <>
      <section className="panel">
        <h3>Compare observed-return series</h3>
        <div className="form-grid bot-rules">
          <label>
            Comparison mode
            <select
              value={mode}
              onChange={(e) => {
                setMode(e.target.value as Mode);
                setPair([]);
                setMatrixIds(null);
                setMatrixOpen(false);
              }}
            >
              {Object.keys(modes).map((key) => (
                <option value={key} key={key}>
                  {modes[key as Mode]}
                </option>
              ))}
            </select>
          </label>
          <label>
            Return frequency
            <select
              value={freq}
              onChange={(e) => {
                setFreq(e.target.value as Frequency);
                setWindow(null);
              }}
            >
              {Object.entries(frequencyLabel).map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Comparison window
            <select
              value={days ?? ""}
              onChange={(e) =>
                setDays(e.target.value ? Number(e.target.value) : null)
              }
            >
              {UI.windows.map((d) => (
                <option key={d} value={d}>
                  {d} days
                </option>
              ))}
              <option value="">Full available history</option>
            </select>
          </label>
          <label>
            Correlation method
            <select
              value={method}
              onChange={(e) => setMethod(e.target.value as Method)}
            >
              <option value="pearson">Pearson</option>
              <option value="spearman">Spearman</option>
            </select>
          </label>
          <label>
            Rolling window
            <select
              value={window ?? defaultWindow}
              onChange={(e) => setWindow(Number(e.target.value))}
            >
              {windows.map((w) => (
                <option value={w} key={w}>
                  {w} observations
                </option>
              ))}
            </select>
          </label>
          {(
            [
              ["Strategy A", first],
              ["Strategy B", second],
            ] as const
          ).map(([label, item], index) => (
            <label key={label}>
              {label}
              <select
                value={item?.id ?? ""}
                onChange={(e) => changeSelection(index, e.target.value)}
              >
                <option value="" disabled>
                  Choose a return series
                </option>
                {items.map((c) => (
                  <option value={c.id} key={c.id}>
                    {runLabel(c)}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
        {candidates.error && (
          <Failure
            error={candidates.error}
            retry={() => void candidates.refetch()}
          />
        )}
        {candidates.isSuccess && items.length < UI.pairSize && (
          <p role="status">
            {mode === "live"
              ? "Start two strategies in the same live paper session to compare them."
              : "At least two eligible series are needed. Run historical backtests or advance a shared paper session."}
          </p>
        )}
      </section>
      {query.fetchStatus === "fetching" && !query.data && <Loading />}
      {query.error && (
        <Failure error={query.error} retry={() => void query.refetch()} />
      )}
      {query.data && (
        <div ref={pairLocation}>
          <PairPanel pair={query.data} method={method} />
        </div>
      )}
      {items.length >= UI.pairSize && (
        <section className="panel">
          <h3>Correlation matrix</h3>
          <div className="matrix-selection">
            {items.map((item) => (
              <label key={item.id}>
                <input
                  type="checkbox"
                  checked={selected.includes(item.id)}
                  disabled={
                    !selected.includes(item.id) &&
                    selected.length >= UI.matrixLimit
                  }
                  onChange={() =>
                    setMatrixIds(
                      selected.includes(item.id)
                        ? selected.filter((id) => id !== item.id)
                        : [...selected, item.id],
                    )
                  }
                />
                {runLabel(item)}
              </label>
            ))}
          </div>
          <button
            type="button"
            disabled={selected.length < UI.pairSize}
            onClick={() => setMatrixOpen(true)}
          >
            Calculate matrix
          </button>
          {matrix.fetchStatus === "fetching" && <Loading />}
          {matrix.error && (
            <Failure error={matrix.error} retry={() => void matrix.refetch()} />
          )}
          {matrix.data && (
            <>
              <p className="muted">
                Blue indicates positive, vermilion negative, and neutral
                unavailable or zero. Each cell shows its aligned count. A
                pairwise-complete matrix is descriptive and may be unsuitable as
                a covariance input.
              </p>
              <div className="market-table">
                <table>
                  <thead>
                    <tr>
                      <th>Strategy</th>
                      {matrix.data.strategies.map((item) => (
                        <th key={item.id}>
                          {item.name} · {item.source} ·{" "}
                          {item.id.slice(ZERO, UI.shortId)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {matrix.data.matrix.map((row, i) => (
                      <tr key={matrix.data.strategies[i].id}>
                        <th scope="row">
                          {matrix.data.strategies[i].name} ·{" "}
                          {matrix.data.strategies[i].id.slice(ZERO, UI.shortId)}
                        </th>
                        {row.map((c, j) => {
                          const a = matrix.data.strategies[i],
                            b = matrix.data.strategies[j];
                          const tone =
                            c.value === null || c.value === ZERO
                              ? "neutral"
                              : c.value > ZERO
                                ? "positive"
                                : "negative";
                          return (
                            <td key={b.id}>
                              <button
                                type="button"
                                data-tone={tone}
                                className="correlation-cell"
                                aria-label={`Compare ${a.name} and ${b.name}: ${stat(c)}, ${c.count} observations`}
                                onClick={() => {
                                  setPair([a.id, b.id]);
                                  pairLocation.current?.scrollIntoView?.({
                                    block: "start",
                                  });
                                }}
                                style={
                                  {
                                    "--strength": Math.abs(c.value ?? ZERO),
                                  } as CSSProperties
                                }
                              >
                                {stat(c)} · n={number(c.count)}
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      )}
      <details className="panel">
        <summary>Calculation methodology</summary>
        <p>
          Returns are matched by UTC interval end. Hourly and daily returns
          compound complete five-minute intervals. Missing periods are excluded.
          Real zero returns are retained.
        </p>
        <p>
          Pearson measures linear co-movement. Spearman uses average ranks for
          ties. Rolling windows are trailing and omit incomplete observations.
          Correlation uses net-of-fee strategy returns.
        </p>
        <p>
          Historical backtests and paper sessions use observed candles and
          simulated execution with funding excluded. Asset analysis uses
          observed traded closes alone. Position overlap uses signed perpetual
          notional without modeled option exposures.
        </p>
        <a href="/chart-license.txt">Chart license and attribution</a>
      </details>
    </>
  );
}
