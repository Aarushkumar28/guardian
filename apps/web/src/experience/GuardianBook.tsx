import { PortfolioScenarios } from "./PortfolioScenarios";
import { ScenarioPrice } from "./ScenarioPrice";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ActionError } from "../components/DeskUI";
import { ComparisonChart } from "../components/ComparisonChart";
import { PAPER_QUERY } from "../api/paper";
import { ProTerminal } from "./ProTerminal";
import { MarkedAmount } from "./MarkedAmount";
import { exposureGroups } from "./exposureGroups";
import { GuardianNetwork } from "./GuardianNetwork";
import {
  assetName,
  cash,
  clock,
  experience,
  pct,
  useFrame,
  type Cut,
  type Receipt,
  type GuardianSnapshot,
} from "./api";

const views = [
  "Overview",
  "Strategy Intelligence",
  "Market Scenarios",
  "Interventions",
] as const;
function Bars({
  rows,
}: {
  rows: { name: string; value: number; label?: string }[];
}) {
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.value)));
  return (
    <ul className="g-bars">
      {rows.map((r) => (
        <li key={r.name}>
          <div>
            <span>{r.name}</span>
            <strong>{r.label ?? cash(r.value)}</strong>
          </div>
          <div className="g-bar-track">
            <i
              data-sign={Math.sign(r.value)}
              style={{ width: pct(Math.abs(r.value) / max) }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

function Overview({
  book,
  review,
}: {
  book: GuardianSnapshot;
  review: (target: string) => void;
}) {
  const positions = book.account.positions;
  const byAsset = new Map<string, number>();
  for (const p of positions)
    byAsset.set(
      p.instrument,
      (byAsset.get(p.instrument) ?? 0) + Math.abs(p.notional),
    );
  const ranked = [...byAsset].sort((a, b) => b[1] - a[1]);
  const gross = ranked.reduce((a, [, v]) => a + v, 0);
  const net = positions.reduce((a, p) => a + p.notional, 0);
  const concentration = ranked[0];
  const btcShare = gross ? (byAsset.get("BTCUSD") ?? 0) / gross : 0;
  const utilization = book.report ? book.report.es95 / book.budget : 0;
  const collisions = exposureGroups(positions)
    .filter(([, ps]) => ps.length > 1)
    .map(([label, ps]) => ({
      label,
      ids: ps.map((p) => p.strategy_instance_id),
      names: ps.map((p) => p.name).join(" and "),
      amount: ps.reduce((v, p) => v + Math.abs(p.notional), 0),
    }))
    .sort((a, b) => b.amount - a.amount);
  const collision = collisions[0];
  const share = (value: number) =>
    book.account.equity > 0
      ? pct(value / book.account.equity) + " of paper equity"
      : "equity share unavailable";
  const observation = collision
    ? `${collision.names} carry ${collision.label} exposure. Together they hold ${cash(collision.amount)}, or ${share(collision.amount)}.`
    : concentration
      ? `${assetName(concentration[0])} is the largest exposure at ${cash(concentration[1])}, or ${share(concentration[1])}.`
      : book.instances.length
        ? "Your portfolio is flat, so current-position modeled risk is zero. Guardian is monitoring for eligible strategy signals."
        : "Activate a paper strategy or place a manual paper trade to start monitoring exposure.";
  const slices = [
    ...book.instances.map((i) => ({
      name: i.name,
      value: i.allocated_capital,
    })),
    { name: "Manual reserve", value: book.account.manual_reserved ?? 0 },
    { name: "Unallocated", value: book.account.unallocated },
  ].filter((i) => i.value > 0);
  const pool = slices.reduce((v, i) => v + i.value, 0);
  const contributions = Object.entries(book.report?.contributions ?? {})
    .filter(([, v]) => v !== 0)
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
  return (
    <div className="guardian-stack">
      <div className="g-insight v51-observation">
        <small>
          {collision ? "Shared directional exposure" : "Portfolio observation"}
        </small>
        <p>{observation}</p>
        {book.report && utilization >= 0.8 && (
          <strong className="risk-alert" data-breach={utilization >= 1}>
            Tail loss uses {pct(utilization)} of the {cash(book.budget)} limit.
          </strong>
        )}
        {book.instances.length > 0 && (
          <button
            onClick={() =>
              review(collision ? "group:" + collision.ids.join(",") : "")
            }
          >
            Explore position reductions →
          </button>
        )}
      </div>
      <div className="guardian-bento">
        <section className="exposure-panel">
          <h2>Market exposure</h2>
          <div
            className="exposure-ring g-ring"
            style={
              {
                "--btc": `${btcShare}turn`,
                background: gross
                  ? "conic-gradient(#008b78 0 var(--btc),#609ff5 var(--btc) 1turn)"
                  : "#cbd7da",
              } as React.CSSProperties
            }
          >
            <div>
              <small>{gross ? "Gross" : "Flat portfolio"}</small>
              <strong>{cash(gross)}</strong>
            </div>
          </div>
          {Array.from(new Set(["BTCUSD", "ETHUSD", ...byAsset.keys()])).map(
            (symbol) => (
              <p key={symbol}>
                {assetName(symbol)} ·{" "}
                {gross
                  ? pct((byAsset.get(symbol) ?? 0) / gross)
                  : "No exposure"}
              </p>
            ),
          )}
          <p>
            Net directional exposure <strong>{cash(net)}</strong>
          </p>
          {book.account.equity > 0 && (
            <small>
              {(gross / book.account.equity).toFixed(2)}× gross exposure /
              equity
            </small>
          )}
        </section>
        <section className="g-panel">
          <h2>Paper equity</h2>
          <strong className="g-equity">
            <MarkedAmount value={book.account.equity} />
          </strong>
          <ComparisonChart
            height={160}
            label="Paper portfolio equity in USD"
            unit="equity"
            startingEquity={book.account.initial_capital}
            series={[
              {
                label: "Equity",
                color: "#008774",
                points: book.curve.map((m) => ({ ts: m.ts, value: m.equity })),
              },
            ]}
          />
          <small>
            Available portfolio marks · Current drawdown{" "}
            {book.drawdown == null ? "—" : pct(book.drawdown)}
          </small>
        </section>
      </div>
      <div className="g-two">
        <section className="g-panel">
          <h2>Capital allocation</h2>
          <div className="capital-stack">
            {slices.map((r, i) => (
              <i
                key={i}
                style={{
                  flex: r.value,
                  background: palette[i % palette.length],
                }}
                title={r.name + " · " + cash(r.value)}
              />
            ))}
          </div>
          {slices.map((r, i) => (
            <p className="capital-key" key={i}>
              <i style={{ background: palette[i % palette.length] }} />
              {r.name}
              <strong>{pct(r.value / pool)}</strong>
            </p>
          ))}
          <small>
            Share of {cash(pool)} allocated, reserved and available capital.
          </small>
        </section>
        <section className="g-panel">
          <h2>Estimated tail loss</h2>
          <strong className="g-equity">
            {book.report ? cash(book.report.es95) : "—"}
          </strong>
          <p>
            {book.report ? pct(utilization) : "—"} of {cash(book.budget)} limit
            · 95% expected shortfall over {book.horizon_days} days
          </p>
          <meter
            aria-label="Expected shortfall as a share of limit"
            min={0}
            max={1}
            value={Math.min(1, utilization)}
          />
          <details>
            <summary>Strategy contributions to tail loss</summary>
            <Bars
              rows={contributions.map(([id, value]) => ({
                name: book.names[id] ?? id,
                value,
              }))}
            />
            <small>Positive amounts add to estimated loss.</small>
          </details>
        </section>
      </div>
      <Timeline book={book} />
    </div>
  );
}
const palette = ["#4379af", "#8982b4", "#379389", "#c08d49", "#a7b8c1"];
function Timeline({ book }: { book: GuardianSnapshot }) {
  const [all, setAll] = useState(false);
  const q = useQuery({
    queryKey: ["guardian", "audit", book.snapshot_id],
    queryFn: experience.history,
    enabled: all,
  });
  const events = all
    ? (q.data?.events ?? book.events)
    : book.events.slice(0, 4);
  const grouped = new Map<number, typeof events>();
  for (const e of events) grouped.set(e.ts, [...(grouped.get(e.ts) ?? []), e]);
  return (
    <section className="g-panel">
      <div className="g-heading">
        <h2>Portfolio activity</h2>
        <button onClick={() => setAll(!all)}>
          {all ? "Show recent" : "Full history"}
        </button>
      </div>
      {!events.length && <p>Strategy activations and fills appear here.</p>}
      <ol className="v3-timeline">
        {[...grouped].map(([ts, items]) => (
          <li key={ts}>
            <time>
              {new Date(ts * 1000).toISOString().slice(0, 10)} · {clock(ts)} UTC
            </time>
            {items.map((e) => (
              <p key={e.id}>
                <b>{book.names[e.strategy] ?? e.strategy}</b> · {e.description}
              </p>
            ))}
          </li>
        ))}
      </ol>
      <ActionError error={q.error} />
    </section>
  );
}
function Stress({
  book,
  cut,
  pro = false,
}: {
  book: GuardianSnapshot;
  cut?: Cut;
  pro?: boolean;
}) {
  const [symbol, setSymbol] = useState("BTCUSD");
  const [second, setSecond] = useState<number>();
  const [move, setMove] = useState(-10);
  const [reference, selectReference] = useState<number>();
  const shock = useQuery({
    queryKey: [
      "guardian",
      "shock",
      symbol,
      move,
      book.snapshot_id,
      cut?.kind,
      cut?.percent,
      cut?.target,
      second,
      cut?.snapshot_id,
    ],
    queryFn: () =>
      experience.shock(
        symbol,
        move / 100,
        cut,
        second === undefined ? undefined : second / 100,
      ),
  });
  const presets = useQuery({
    queryKey: ["guardian", "shock-presets"],
    queryFn: experience.shockPresets,
    staleTime: Infinity,
  });
  const preset = presets.data?.presets[symbol];
  const [replay, setReplay] = useState<number>();
  const simulation = useQuery({
    queryKey: ["guardian", "replay", replay, book.instances.map((i) => i.id)],
    queryFn: () => experience.historicalStress(replay!),
    enabled: replay !== undefined,
    staleTime: Infinity,
  });
  const s = shock.data;
  return (
    <section className="g-panel g-stress">
      <h2>Market scenarios</h2>
      <div className="g-controls">
        {(
          [
            ["Correction", -10],
            ["Crash", -30],
            ["Rally", 15],
          ] as const
        ).map(([label, n]) => (
          <button
            aria-pressed={move === n}
            key={label}
            onClick={() => {
              setMove(n);
              selectReference(undefined);
            }}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="g-controls">
        <label>
          Asset
          <select
            value={symbol}
            onChange={(e) => {
              setSymbol(e.target.value);
              selectReference(undefined);
            }}
          >
            <option>BTCUSD</option>
            <option>ETHUSD</option>
          </select>
        </label>
        <label>
          Price move · {pct(move / 100)}
          <input
            type="range"
            min="-50"
            max="50"
            step="0.5"
            value={move}
            onChange={(e) => {
              setMove(Number(e.target.value));
              selectReference(undefined);
            }}
          />
        </label>
        {preset && (
          <button
            onClick={() => {
              setMove(preset[1] * 100);
              selectReference(preset[0]);
            }}
          >
            Use strongest session decline
          </button>
        )}
      </div>
      {pro && (
        <div className="g-controls">
          <label>
            <input
              type="checkbox"
              checked={second !== undefined}
              onChange={(e) => setSecond(e.target.checked ? -10 : undefined)}
            />{" "}
            Add {symbol === "BTCUSD" ? "ETH" : "BTC"} shock
          </label>
          {second !== undefined && (
            <label>
              Second price move · {second}%{" "}
              <input
                type="range"
                min={-50}
                max={50}
                value={second}
                onChange={(e) => setSecond(Number(e.target.value))}
              />
            </label>
          )}
        </div>
      )}
      {reference && (
        <p>
          Observed move on{" "}
          {new Date(reference * 1000).toISOString().slice(0, 10)} UTC, applied
          to current positions.
        </p>
      )}
      {s && (
        <>
          {s.mark != null ? (
            <ScenarioPrice mark={s.mark} move={move / 100} />
          ) : (
            <p>Asset mark unavailable.</p>
          )}
          <small>Fixed positions · Snapshot {s.snapshot_id.slice(0, 8)}</small>
          <div className="g-two">
            <div>
              <small>Estimated change in equity</small>
              <strong className="g-equity">{cash(s.pnl)}</strong>
              <p>
                {pct(Math.max(0, -s.pnl) / s.budget)} of portfolio loss limit
              </p>
            </div>
            <div>
              <small>Remaining equity</small>
              <strong className="g-equity">{cash(s.remaining_equity)}</strong>
              <p>
                {cash(s.exposure)} signed exposure to {assetName(symbol)}
              </p>
            </div>
          </div>
          {s.mitigated_pnl != null ? (
            <table className="scenario-table">
              <caption>
                Identical shock at the quoted marks, before costs
              </caption>
              <thead>
                <tr>
                  <th>Portfolio</th>
                  <th>Selected shock</th>
                  <th>Reverse shock</th>
                  <th>Remaining equity</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ["Current", s.pnl],
                  ["Proposed", s.mitigated_pnl],
                ].map(([label, pnl]) => (
                  <tr key={label}>
                    <th>{label}</th>
                    <td>{cash(Number(pnl))}</td>
                    <td>{cash(-Number(pnl))}</td>
                    <td>{cash(s.remaining_equity - s.pnl + Number(pnl))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <small>
              Preview an intervention to compare it under this same shock.
            </small>
          )}
          {pro && <DetailsSensitivity exposure={s.exposure} />}
          <h3>Strategy P&amp;L</h3>
          {!Object.keys(s.rows).length && (
            <p>
              There are no open positions to reprice. A paper fill will add its
              strategy contribution here.
            </p>
          )}
          <Bars
            rows={Object.entries(s.rows).map(([id, value]) => ({
              name: book.names[id] ?? "Manual position",
              value,
            }))}
          />
        </>
      )}
      <small>
        Immediate fixed-position estimate. Trading rules stay frozen during the
        shock. Fees, funding, slippage and liquidation are excluded.
      </small>
      {preset && (
        <details>
          <summary>Replay strategy rules through the selected day</summary>
          <p>
            Runs today's strategy settings from the start of the recording
            through the chosen day. Positions can carry into the day. Paper fees
            and slippage apply, and funding is excluded.
          </p>
          <button onClick={() => setReplay(preset[0])}>
            Run historical simulation
          </button>
          {replay !== undefined && simulation.isPending && (
            <p role="status">Simulating strategy rules…</p>
          )}
          {simulation.data && (
            <>
              <small>
                Strategy P&L on{" "}
                {new Date(replay! * 1000).toISOString().slice(0, 10)} UTC
              </small>
              <Bars
                rows={Object.entries(simulation.data.rows).flatMap(
                  ([id, value]) =>
                    value === null
                      ? []
                      : [{ name: book.names[id] ?? id, value }],
                )}
              />
              {Object.values(simulation.data.rows).some((v) => v === null) && (
                <p>Some strategies could not warm up on this window.</p>
              )}
            </>
          )}
          <ActionError error={simulation.error} />
        </details>
      )}
      <ActionError error={shock.error ?? presets.error} />
    </section>
  );
}

function DetailsSensitivity({ exposure }: { exposure: number }) {
  return (
    <details>
      <summary>Selected asset sensitivity</summary>
      <Bars
        rows={[-0.2, -0.1, 0.1, 0.2].map((move) => ({
          name: pct(move) + " move",
          value: move * exposure,
        }))}
      />
      <small>Other prices held fixed.</small>
    </details>
  );
}
function Mitigation({
  book,
  locked,
  cut,
  setCut,
  scenarios,
  openAudit,
  live,
  initialTarget,
}: {
  book: GuardianSnapshot;
  locked: boolean;
  cut: Cut | null | undefined;
  setCut: (c: Cut | null | undefined) => void;
  scenarios: () => void;
  openAudit: () => void;
  live: boolean;
  initialTarget?: string;
}) {
  const playback = useFrame((f) => f.state).data;
  const cache = useQueryClient();
  const [percent, setPercent] = useState(cut?.percent ?? 50);
  const [target, setTarget] = useState(initialTarget ?? cut?.target ?? "");
  const [result, setResult] = useState<Receipt>();
  const [frozen, setFrozen] = useState(!!cut || initialTarget !== undefined);
  const eligible = book.account.positions.filter(
    (p) => p.strategy_id !== "MANUAL" && p.contracts > 0,
  );
  const preview = useQuery({
    queryKey: ["guardian", "studio", book.snapshot_id, percent, target],
    queryFn: () => experience.previewCut(book.snapshot_id, percent, target),
    enabled: frozen && (live || playback === "paused") && !!eligible.length,
    staleTime: Infinity,
  });
  const freeze = useMutation({
    mutationFn: async () => {
      if (!live) await experience.control("pause");
    },
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: ["experience", "frame"] });
      setFrozen(true);
      setCut(undefined);
      setResult(undefined);
    },
  });
  const resume = useMutation({
    mutationFn: () => experience.control("play"),
    onSuccess: () =>
      cache.invalidateQueries({ queryKey: ["experience", "frame"] }),
  });
  const approval = useMutation({
    mutationFn: experience.approveCut,
    onSuccess: async (receipt) => {
      setResult(receipt);
      setCut(undefined);
      setFrozen(false);
      await Promise.all(
        [["guardian"], PAPER_QUERY, ["experience", "frame"]].map((queryKey) =>
          cache.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
  const quote = preview.data?.suggestion ?? (frozen ? undefined : cut);
  const ready =
    !live &&
    quote &&
    playback === "paused" &&
    book.snapshot_id === quote.snapshot_id &&
    !locked;
  const breach = book.report && book.report.es95 > book.budget;
  return (
    <section className="guardian-stack">
      <div className="g-insight">
        <h2>Risk Optimization Studio</h2>
        <p>
          {breach
            ? "Estimated tail loss exceeds the portfolio limit."
            : book.report
              ? "Your current risk estimate requires no immediate intervention under the configured limit."
              : "A current risk estimate is unavailable."}
        </p>
      </div>
      <div className="v4-grid">
        <section className="g-panel v4-stack">
          <h3>Reduction objective</h3>
          <label>
            Target{" "}
            <select
              value={target}
              disabled={approval.isPending}
              onChange={(e) => {
                setTarget(e.target.value);
                setCut(undefined);
              }}
            >
              {initialTarget?.startsWith("group:") && (
                <option value={initialTarget}>
                  Reduce the strategies sharing exposure
                </option>
              )}
              <option value="">Proportional reduction</option>
              <option value="concentration">
                Reduce the largest remaining asset exposure
              </option>
              <option value="auto">
                Evaluate candidates against the risk limit
              </option>
              {eligible.map((p) => (
                <option
                  value={p.strategy_instance_id}
                  key={p.strategy_instance_id}
                >
                  Reduce {p.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Desired reduction · {percent}%{" "}
            <input
              type="range"
              min={1}
              max={100}
              value={percent}
              disabled={approval.isPending}
              onChange={(e) => {
                setPercent(Number(e.target.value));
                setCut(undefined);
              }}
            />
          </label>
          <div className="g-controls">
            {[25, 50, 75, 100].map((n) => (
              <button
                key={n}
                aria-pressed={percent === n}
                disabled={approval.isPending}
                onClick={() => {
                  setPercent(n);
                  if (n === 100) setTarget("");
                  setCut(undefined);
                }}
              >
                {n === 100 ? "Emergency exit" : n + "%"}
              </button>
            ))}
          </div>
          {target === "concentration" && (
            <small>
              Among eligible cuts within the risk limit, favors the smallest
              remaining gross exposure in the largest asset. If none meet the
              limit, compares all eligible cuts.
            </small>
          )}
          <p>
            Reductions round down to whole contract lots.{" "}
            {live
              ? "Live paper previews are advisory."
              : "Replay approval pauses entries for the affected strategies."}
          </p>
          <p>
            Portfolio mark{" "}
            {book.market_as_of
              ? new Date(book.market_as_of * 1000).toLocaleString("en-GB", {
                  timeZone: "UTC",
                  timeZoneName: "short",
                })
              : "unavailable"}
          </p>
          <ul>
            {eligible
              .filter((p) =>
                target.startsWith("group:")
                  ? target.slice(6).split(",").includes(p.strategy_instance_id)
                  : !eligible.some(
                      (item) => item.strategy_instance_id === target,
                    ) || p.strategy_instance_id === target,
              )
              .map((p) => (
                <li key={p.strategy_instance_id}>
                  {p.name} · {p.instrument} · {p.contracts} contracts ·{" "}
                  {cash(p.notional)}
                </li>
              ))}
          </ul>
          {target === "auto" && (
            <small>
              Compares one cut per strategy among the six largest eligible
              positions and a proportional cut. Among quotes within budget it
              favors fewer affected strategies and lower costs. Otherwise it
              shows the lowest remaining estimate.
            </small>
          )}
          {!eligible.length ? (
            <p>
              No eligible automated positions. Manual trades remain under your
              control.
            </p>
          ) : (
            <button
              disabled={freeze.isPending || approval.isPending}
              onClick={() => freeze.mutate()}
            >
              {live
                ? "Preview position reductions"
                : frozen && playback === "paused"
                  ? "Refresh paused snapshot"
                  : "Pause replay & explore reductions"}
            </button>
          )}
          {!live && (
            <small>
              Exploring freezes the rehearsal clock. Strategy entries pause
              after an approved fill.
            </small>
          )}
          {frozen && preview.isFetching && (
            <p role="status">Recalculating projection…</p>
          )}
          {frozen && !live && playback !== "paused" && (
            <p>Replay resumed. Pause it for a new quote.</p>
          )}
          {preview.data?.suggestion === null && frozen && (
            <p>
              No whole-lot cut for this selection reduces estimated tail loss.
            </p>
          )}
          <ActionError
            error={freeze.error ?? preview.error ?? approval.error}
          />
        </section>
        {!quote && (
          <aside className="risk-context">
            <small>Current portfolio</small>
            <h3>{book.report ? cash(book.report.es95) : "Unavailable"}</h3>
            <p>{book.horizon_days}-day expected shortfall</p>
            <p>Risk limit {cash(book.budget)}</p>
          </aside>
        )}
        {quote && (
          <section className="g-panel v4-stack">
            <h3>Projected portfolio</h3>
            <p>
              Requested cut {quote.percent ?? percent}% · Executable cut{" "}
              {Object.values(quote.cuts).reduce((a, b) => a + b, 0)} whole
              contracts after rounding down.
            </p>
            {quote.gross_before > 0 && (
              <p>
                Projected gross exposure reduction{" "}
                {pct(1 - quote.gross_after / quote.gross_before)}.
              </p>
            )}
            {quote.before > 0 && (
              <strong className="g-equity">
                {pct(1 - quote.after / quote.before)} estimated tail-loss
                reduction
              </strong>
            )}
            <VerticalComparison
              before={quote.before}
              after={quote.after}
              label={book.horizon_days + "-day expected shortfall"}
            />
            <p>
              Gross {cash(quote.gross_before)} → {cash(quote.gross_after)} · Net{" "}
              {cash(quote.net_before)} → {cash(quote.net_after)}
            </p>
            <p>{cash(quote.estimated_cost)} estimated fees and slippage</p>
            <p>
              {Object.entries(quote.cuts)
                .map(
                  ([id, n]) =>
                    (book.names[id] ?? id) + " · reduce " + n + " contracts",
                )
                .join(" / ")}
            </p>
            <div className="g-controls">
              <button
                disabled={!ready}
                onClick={() => {
                  setCut(quote);
                  scenarios();
                }}
              >
                Compare identical shock
              </button>
              <button
                className="action"
                disabled={!ready || approval.isPending}
                onClick={() => approval.mutate(quote)}
              >
                Approve simulated reduction
              </button>
            </div>
            {book.snapshot_id !== quote.snapshot_id && (
              <p>Snapshot changed. Refresh the preview before approval.</p>
            )}
          </section>
        )}
      </div>
      {result && (
        <section
          className="g-panel v4-stack intervention-receipt"
          role="status"
        >
          <h3>{result.fills.length} simulated fills confirmed</h3>
          <div className="g-controls">
            <button onClick={openAudit}>View execution audit</button>
            {playback === "paused" && (
              <button
                disabled={resume.isPending}
                onClick={() => resume.mutate()}
              >
                Resume market
              </button>
            )}
          </div>
          <ActionError error={resume.error} />
          {result.proposal && (
            <VerticalComparison
              before={result.proposal.before}
              after={result.actual_es}
              label="Recalculated expected shortfall at next market mark"
            />
          )}
          <p>
            Remaining gross {cash(result.actual_gross)} · net{" "}
            {cash(result.actual_net ?? 0)} · actual fees and slippage{" "}
            {cash(result.actual_cost ?? 0)}
          </p>
          {result.proposal && (
            <p>
              At the original marks, gross exposure would be{" "}
              {cash(result.proposal.gross_after)} after the confirmed contract
              reductions.
            </p>
          )}
          <ul>
            {result.fills.map((f) => (
              <li key={(f.strategy ?? "") + f.order_id}>
                {book.names[f.strategy ?? ""] ?? f.strategy} · sold{" "}
                {f.contracts} at {cash(f.price)} · entries paused
              </li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}

function VerticalComparison({
  before,
  after,
  label,
}: {
  before: number;
  after: number;
  label: string;
}) {
  const max = Math.max(1, before, after);
  return (
    <figure className="v4-compare">
      <figcaption>{label}</figcaption>
      <div>
        {[
          ["Before", before],
          ["After", after],
        ].map(([name, value]) => (
          <section key={name}>
            <strong>{cash(Number(value))}</strong>
            <i style={{ height: pct(Number(value) / max) }} />
            <small>{name}</small>
          </section>
        ))}
      </div>
    </figure>
  );
}

export function GuardianBook({
  locked,
  live = false,
  comparison,
  choose,
}: {
  locked: boolean;
  live?: boolean;
  comparison?: React.ReactNode;
  choose?: (page: "Marketplace" | "Build a bot") => void;
}) {
  const [auditFirst, setAuditFirst] = useState(false);
  const [pro, setPro] = useState(
    () => localStorage.getItem("guardian-view-mode") === "pro",
  );
  const directReview =
    new URLSearchParams(location.search).get("review") === "reductions";
  const [view, select] = useState<(typeof views)[number]>(
    comparison
      ? "Strategy Intelligence"
      : directReview
        ? "Interventions"
        : new URLSearchParams(location.search).has("scenario") ||
            new URLSearchParams(location.search).get("guardian_view") ===
              "scenarios"
          ? "Market Scenarios"
          : "Overview",
  );
  const [initialTarget, seedTarget] = useState<string>();
  function review(target: string) {
    seedTarget(target);
    select("Interventions");
    if (!live) void experience.control("pause").catch(() => undefined);
  }
  const [cut, setCut] = useState<Cut | null>();
  const q = useQuery({
    queryKey: ["guardian", "snapshot"],
    queryFn: experience.guardian,
    refetchInterval: 1300,
  });
  const book = q.data;
  const eventClock = useFrame(
    (frame) => ({ state: frame.state, ts: frame.as_of }),
    directReview,
  ).data;
  const readyForEventReview =
    directReview &&
    eventClock?.state === "paused" &&
    book?.market_as_of === eventClock.ts &&
    book?.account.positions.some((p) => p.contracts > 0);
  const eventGroup =
    readyForEventReview && book
      ? exposureGroups(book.account.positions)
          .map(([, positions]) => positions)
          .filter((positions) => positions.length > 1)
          .sort(
            (a, b) =>
              b.reduce((sum, p) => sum + Math.abs(p.notional), 0) -
              a.reduce((sum, p) => sum + Math.abs(p.notional), 0),
          )[0]
      : undefined;
  const eventTarget = readyForEventReview
    ? eventGroup
      ? "group:" + eventGroup.map((p) => p.strategy_instance_id).join(",")
      : ""
    : undefined;
  return (
    <div className="guardian-v3">
      <header className="guardian-mast">
        <div>
          <small>Paper portfolio</small>
          <h1>Guardian</h1>
        </div>
        <div className="mode-toggle" aria-label="Experience mode">
          {["Insights", "Pro"].map((m) => (
            <button
              key={m}
              aria-pressed={pro === (m === "Pro")}
              onClick={() => {
                setAuditFirst(false);
                setPro(m === "Pro");
                localStorage.setItem("guardian-view-mode", m.toLowerCase());
              }}
            >
              {m}
            </button>
          ))}
        </div>
      </header>
      {!pro && (
        <nav aria-label="Guardian views" className="g-subnav">
          {views.map((v) => (
            <button
              key={v}
              aria-current={v === view ? "page" : undefined}
              onClick={() => select(v)}
            >
              {v}
            </button>
          ))}
        </nav>
      )}
      {q.isPending && <p role="status">Reading the paper portfolio…</p>}
      <ActionError error={q.error} />
      {book && (
        <div key={pro ? "Pro" : view} className="guardian-content">
          {pro ? (
            <ProTerminal
              auditFirst={auditFirst}
              book={book}
              stress={
                <Stress
                  book={book}
                  cut={cut?.snapshot_id === book.snapshot_id ? cut : undefined}
                  pro
                />
              }
            />
          ) : view === "Overview" ? (
            <Overview book={book} review={review} />
          ) : view === "Strategy Intelligence" ? (
            <>
              <GuardianNetwork book={book} />
              {comparison}
            </>
          ) : view === "Market Scenarios" ? (
            <>
              <PortfolioScenarios
                book={book}
                choose={choose ?? (() => undefined)}
                intelligence={() => select("Strategy Intelligence")}
              />
              <details>
                <summary>Manual scenario analysis</summary>
                <Stress
                  book={book}
                  cut={cut?.snapshot_id === book.snapshot_id ? cut : undefined}
                />
              </details>
            </>
          ) : (
            <Mitigation
              book={book}
              locked={locked}
              live={live}
              key={readyForEventReview ? "event" : "overview"}
              initialTarget={initialTarget ?? eventTarget}
              cut={cut}
              setCut={setCut}
              openAudit={() => {
                setAuditFirst(true);
                setPro(true);
                localStorage.setItem("guardian-view-mode", "pro");
              }}
              scenarios={() => select("Market Scenarios")}
            />
          )}
        </div>
      )}
    </div>
  );
}
