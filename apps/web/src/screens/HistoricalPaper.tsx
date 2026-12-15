import { type FormEvent, type ReactNode, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  paperApi,
  PAPER_QUERY,
  PAPER_UI,
  type HistoricalPaperSession,
  type LiveFeedState,
  type LivePaperSession,
  type PaperDataset,
  type PaperDetail,
  type PaperInstance,
} from "../api/paper";
import { MARKET_UI } from "../api/marketplace";
import { INTELLIGENCE_UI } from "../api/intelligence";
import { ActionError, Failure, Loading } from "../components/DeskUI";
import { EquityCurve } from "../components/EquityCurve";
import { ONE, POLL_MS, TIME_UNITS, ZERO } from "../constants";
import { number, utc } from "../format";

const currency = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
const rate = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumFractionDigits: MARKET_UI.percentDigits,
});

function instant(ts: number) {
  return new Date(ts * TIME_UNITS.millisecondsPerSecond).toISOString();
}

function time(ts: number | null | undefined) {
  return ts == null ? "—" : utc(instant(ts));
}

function windowInput(ts: number) {
  return instant(ts).slice(ZERO, MARKET_UI.isoMinuteEnd);
}

function usePaperAction() {
  const query = useQueryClient();
  return useMutation({
    mutationFn: (action: () => Promise<unknown>) => action(),
    onSuccess: async () => {
      await Promise.all([
        query.invalidateQueries({ queryKey: PAPER_QUERY }),
        query.invalidateQueries({ queryKey: ["marketplace"] }),
      ]);
    },
  });
}

function SessionSetup({
  choices,
}: {
  choices: Record<string, PaperDataset[]>;
}) {
  const [btc, setBtc] = useState("");
  const [eth, setEth] = useState("");
  const action = usePaperAction();
  const btcOptions = choices.BTCUSD ?? [];
  const ethOptions = choices.ETHUSD ?? [];
  const [firstBtc] = btcOptions;
  const [firstEth] = ethOptions;
  const left = btcOptions.find((d) => d.id === btc) ?? firstBtc;
  const right = ethOptions.find((d) => d.id === eth) ?? firstEth;
  if (!left || !right)
    return (
      <p role="status">
        Import complete BTCUSD and ETHUSD five-minute datasets to create a
        session.
      </p>
    );
  const start = Math.max(left.request.start, right.request.start);
  const end = Math.min(left.finalized_end, right.finalized_end);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const epoch = (key: string) =>
      Date.parse(`${fields.get(key)}Z`) / TIME_UNITS.millisecondsPerSecond;
    action.mutate(() =>
      paperApi.startSession({
        datasets: { BTCUSD: left.id, ETHUSD: right.id },
        start: epoch("start"),
        end: epoch("end"),
      }),
    );
  }
  return (
    <>
      <form onSubmit={submit}>
        <fieldset disabled={action.isPending} className="market-fieldset">
          <legend>Shared BTC and ETH timeline</legend>
          <div className="form-grid">
            <label>
              BTCUSD observed dataset
              <select
                value={left.id}
                onChange={(event) => setBtc(event.target.value)}
              >
                {btcOptions.map((d) => (
                  <option key={d.id} value={d.id}>
                    {time(d.request.start)} – {time(d.finalized_end)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              ETHUSD observed dataset
              <select
                value={right.id}
                onChange={(event) => setEth(event.target.value)}
              >
                {ethOptions.map((d) => (
                  <option key={d.id} value={d.id}>
                    {time(d.request.start)} – {time(d.finalized_end)}
                  </option>
                ))}
              </select>
            </label>
            {start < end && (
              <>
                <label>
                  Session start (UTC)
                  <input
                    key={start}
                    name="start"
                    type="datetime-local"
                    step={PAPER_UI.candleSeconds}
                    min={windowInput(start)}
                    max={windowInput(end)}
                    defaultValue={windowInput(start)}
                    required
                  />
                </label>
                <label>
                  Session end, exclusive (UTC)
                  <input
                    key={end}
                    name="end"
                    type="datetime-local"
                    step={PAPER_UI.candleSeconds}
                    min={windowInput(start)}
                    max={windowInput(end)}
                    defaultValue={windowInput(end)}
                    required
                  />
                </label>
              </>
            )}
          </div>
          <p className="muted">
            A new session preserves earlier records. Stop and close positions in
            the current session before replacing it.
          </p>
          {start < end ? (
            <button>Create session</button>
          ) : (
            <p role="status">The selected datasets have no shared period.</p>
          )}
        </fieldset>
      </form>
      <ActionError error={action.error} />
    </>
  );
}

function HistoricalClock({
  session,
  switching,
}: {
  session: HistoricalPaperSession | null;
  switching: boolean;
}) {
  const options = useQuery({
    queryKey: [...PAPER_QUERY, "datasets"],
    queryFn: ({ signal }) => paperApi.datasets(signal),
  });
  const action = usePaperAction();
  const playing = session?.status === "playing";
  const complete = session?.status === "completed";
  return (
    <section className="panel">
      <h3>Historical Paper Replay</h3>
      <p className="muted">
        Observed Delta Exchange India candles · simulated execution · funding
        excluded
      </p>
      {session && (
        <>
          <p role="status">
            Session {session.status} ·{" "}
            {session.cursor === session.start
              ? "Before first candle"
              : time(session.cursor)}
          </p>
          <progress
            aria-label="Historical session progress"
            max={session.end - session.start}
            value={session.cursor - session.start}
          />
          <p className="muted">
            {time(session.start)} to {time(session.end)} ·{" "}
            {rate.format(
              (session.cursor - session.start) / (session.end - session.start),
            )}{" "}
            complete
          </p>
          {session.market && (
            <p>
              {Object.entries(session.market)
                .map(
                  ([symbol, bar]) => `${symbol} ${currency.format(bar.close)}`,
                )
                .join(" · ")}
            </p>
          )}
          {session.last_error && (
            <p role="alert">
              Replay paused.{" "}
              {session.last_error === "paper_market_gap"
                ? "An aligned candle is missing."
                : "The saved strategy version cannot execute."}
            </p>
          )}
          <div className="paper-controls">
            <button
              type="button"
              disabled={complete || action.isPending}
              onClick={() =>
                action.mutate(() =>
                  paperApi.sessionControl(
                    session.id,
                    playing ? "pause" : "play",
                  ),
                )
              }
            >
              {playing ? "Pause market" : "Play market"}
            </button>
            <button
              type="button"
              disabled={complete || playing || action.isPending}
              onClick={() =>
                action.mutate(() =>
                  paperApi.sessionControl(session.id, "step", {
                    cursor: session.cursor,
                  }),
                )
              }
            >
              Step forward
            </button>
            <button
              type="button"
              disabled={complete || playing || action.isPending}
              onClick={() =>
                action.mutate(() =>
                  paperApi.sessionControl(session.id, "step", {
                    cursor: session.cursor,
                    count: PAPER_UI.dayBars,
                  }),
                )
              }
            >
              Advance one day
            </button>
            <label>
              Playback speed{" "}
              <select
                value={session.speed}
                disabled={action.isPending}
                onChange={(event) => {
                  const speed = Number(event.target.value);
                  action.mutate(() =>
                    paperApi.sessionControl(session.id, "speed", { speed }),
                  );
                }}
              >
                {PAPER_UI.speeds.map((speed) => (
                  <option key={speed} value={speed}>
                    {speed} candles/sec
                  </option>
                ))}
              </select>
            </label>
          </div>
        </>
      )}
      <ActionError error={action.error} />
      {options.error ? (
        <Failure error={options.error} retry={() => void options.refetch()} />
      ) : (
        options.data &&
        (session || switching ? (
          <details>
            <summary>
              {switching
                ? "Switch to historical replay"
                : "Start a new session"}
            </summary>
            <SessionSetup choices={options.data.items} />
          </details>
        ) : (
          <SessionSetup choices={options.data.items} />
        ))
      )}
    </section>
  );
}

const liveStatus: Record<LiveFeedState["state"], string> = {
  idle: "Ready to start",
  disabled: "Live feed disabled on the API",
  connecting: "Waiting for BTCUSD and ETHUSD candle updates",
  connected: "Connected to Delta",
  gap: "Waiting for missing candle",
  data_unavailable: "Waiting for Delta’s finalized candle history",
  reconnecting: "Reconnecting to Delta",
  recovering: "Recovering missed candles",
};

function LiveClock({ session }: { session: LivePaperSession | null }) {
  const feed = useQuery({
    queryKey: [...PAPER_QUERY, "live"],
    queryFn: ({ signal }) => paperApi.liveStatus(signal),
    refetchInterval: POLL_MS,
  });
  const action = usePaperAction();
  return (
    <section className="panel">
      <h3>Live Paper Trading</h3>
      <p className="muted">
        Delta Exchange India public market data · simulated orders and fills ·
        funding excluded
      </p>
      {feed.error && (
        <Failure error={feed.error} retry={() => void feed.refetch()} />
      )}
      {feed.data && (
        <p role="status">
          {liveStatus[feed.data.state]}
          {feed.data.state === "gap" &&
            ` · ${time(feed.data.missing_candle_open)}`}
        </p>
      )}
      {session ? (
        <p>
          Last finalized close {session.market ? time(session.cursor) : "—"}
          {session.market &&
            Object.entries(session.market).map(
              ([symbol, bar]) => ` · ${symbol} ${currency.format(bar.close)}`,
            )}
        </p>
      ) : (
        <button
          type="button"
          disabled={!feed.data?.enabled || action.isPending}
          onClick={() => action.mutate(paperApi.startLive)}
        >
          Start live paper session
        </button>
      )}
      <ActionError error={action.error} />
    </section>
  );
}

function InstanceActions({ instance }: { instance: PaperInstance }) {
  const action = usePaperAction();
  const fn =
    (
      item: "start" | "pause" | "resume" | "stop",
      policy?: "retain" | "close",
    ) =>
    () =>
      action.mutate(() => paperApi.strategyControl(instance.id, item, policy));
  const normalStop =
    !instance.released &&
    instance.status !== "stopped" &&
    instance.status !== "stopping";
  const close =
    !instance.released &&
    Boolean(instance.latest?.contracts) &&
    instance.status !== "stopping";
  return (
    <>
      <div className="paper-controls">
        {instance.status === "subscribed" && (
          <button
            type="button"
            disabled={action.isPending}
            onClick={fn("start")}
          >
            Start
          </button>
        )}
        {instance.status === "running" && (
          <button
            type="button"
            disabled={action.isPending}
            onClick={fn("pause")}
          >
            Pause strategy
          </button>
        )}
        {instance.status === "paused" && (
          <button
            type="button"
            disabled={action.isPending}
            onClick={fn("resume")}
          >
            Resume
          </button>
        )}
        {normalStop && (
          <button
            type="button"
            disabled={action.isPending}
            onClick={fn("stop", "retain")}
          >
            Stop and retain
          </button>
        )}
        {close && (
          <button
            type="button"
            disabled={action.isPending}
            onClick={fn("stop", "close")}
          >
            Close at next open
          </button>
        )}
      </div>
      <ActionError error={action.error} />
    </>
  );
}

function RecordTable({
  title,
  headers,
  rows,
}: {
  title: string;
  headers: string[];
  rows: ReactNode[][];
}) {
  return (
    <details>
      <summary>
        {title} ({number(rows.length)})
      </summary>
      {rows.length === ZERO ? (
        <p className="muted">No records yet.</p>
      ) : (
        <div className="market-table">
          <table>
            <thead>
              <tr>
                {headers.map((label) => (
                  <th key={label}>{label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows
                .slice(-PAPER_UI.historyRows)
                .reverse()
                .map((row, i) => (
                  <tr key={i}>
                    {row.map((cell, column) => (
                      <td key={column}>{cell}</td>
                    ))}
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  );
}

function PaperHistory({ detail }: { detail: PaperDetail }) {
  const {
    instance,
    session,
    equity,
    orders,
    signals,
    fills,
    lifecycle,
    costs,
  } = detail;
  const live = instance.execution_mode === "live_paper";
  const stride = Math.max(
    ONE,
    Math.ceil(equity.length / MARKET_UI.maxChartPoints),
  );
  const points = equity.filter(
    (_, i) => i % stride === ZERO || i === equity.length - ONE,
  );
  return (
    <>
      <p>
        {instance.instrument} · {instance.status} ·{" "}
        {live ? "Live Paper Trading" : "Historical Paper Replay"}
      </p>
      <p className="muted">
        Last decision evaluation {time(instance.last_evaluated)} · Latest signal{" "}
        {instance.latest_signal
          ? `${instance.latest_signal.side} · ${time(instance.latest_signal.ts)}`
          : "—"}
      </p>
      <p className="muted">
        Realized {currency.format(instance.latest?.realized_pnl ?? ZERO)} before
        fees · Unrealized{" "}
        {currency.format(instance.latest?.unrealized_pnl ?? ZERO)}
      </p>
      <p className="muted">
        Session {session?.id ?? "not started"} · Fees{" "}
        {currency.format(costs.fees)} · Slippage{" "}
        {currency.format(costs.slippage)} · Funding excluded
      </p>
      <details>
        <summary>Strategy configuration and dataset</summary>
        <pre>
          {JSON.stringify(
            {
              config: instance.config,
              dataset: session?.datasets[instance.instrument],
            },
            null,
            MARKET_UI.percentDigits,
          )}
        </pre>
      </details>
      {points.length > ZERO ? (
        <EquityCurve points={points} />
      ) : (
        <p>No session equity marks yet.</p>
      )}
      <p className="muted">
        Showing the most recent {PAPER_UI.historyRows} records in each table.
        Returns are five-minute observations.
      </p>
      <RecordTable
        title="Positions, equity and returns"
        headers={["Close (UTC)", "Contracts", "Notional", "Equity", "Return"]}
        rows={equity.map((mark) => [
          time(mark.ts),
          number(mark.contracts),
          currency.format(mark.exposure_notional),
          currency.format(mark.equity),
          mark.periodic_return == null
            ? "—"
            : rate.format(mark.periodic_return),
        ])}
      />
      <RecordTable
        title="Lifecycle"
        headers={["Market time", "Action", "Status", "Position policy"]}
        rows={lifecycle.map((event) => [
          time(event.ts),
          event.action,
          event.status,
          event.policy ?? "—",
        ])}
      />
      <RecordTable
        title="Signals"
        headers={["Decision close", "Side"]}
        rows={signals.map((s) => [time(s.ts), s.side])}
      />
      <RecordTable
        title="Orders"
        headers={[
          "Decision close",
          "Side",
          "Status",
          ...(live ? ["Eligible open"] : []),
        ]}
        rows={orders.map((p) => [
          time(p.ts),
          p.side,
          p.status,
          ...(live ? [time(p.eligible_open_ts)] : []),
        ])}
      />
      <RecordTable
        title="Simulated fills"
        headers={[
          "Fill open",
          "Side",
          "Contracts",
          "Price",
          "Fee",
          ...(live ? ["Recorded at"] : []),
        ]}
        rows={fills.map((f) => [
          time(f.ts),
          f.side,
          number(f.contracts),
          currency.format(f.price),
          currency.format(f.fee),
          ...(live ? [time(f.recorded_at)] : []),
        ])}
      />
    </>
  );
}

function PaperInstanceDetail({ id }: { id: string }) {
  const detail = useQuery({
    queryKey: [...PAPER_QUERY, "instance", id],
    queryFn: ({ signal }) => paperApi.detail(id, signal),
    refetchInterval: POLL_MS,
  });
  return (
    <section className="panel">
      <h3>Strategy execution history</h3>
      {detail.error ? (
        <Failure error={detail.error} retry={() => void detail.refetch()} />
      ) : detail.data ? (
        <PaperHistory detail={detail.data} />
      ) : (
        <Loading />
      )}
    </section>
  );
}

export function MyStrategies({
  onCompare,
  liveOnly = false,
}: {
  liveOnly?: boolean;
  onCompare?: (
    id: string,
    otherId: string | undefined,
    mode: "paper" | "live",
  ) => void;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const subscriptions = useQuery({
    queryKey: [...PAPER_QUERY, "subscriptions"],
    queryFn: ({ signal }) => paperApi.subscriptions(signal),
    refetchInterval: POLL_MS,
  });
  const session = useQuery({
    queryKey: [...PAPER_QUERY, "session"],
    queryFn: ({ signal }) => paperApi.session(signal),
    refetchInterval: POLL_MS,
  });
  const comparable = compareIds.filter((id) =>
    subscriptions.data?.items.some(
      (item) => item.id === id && item.status === "running",
    ),
  );
  const current = session.data?.id ? session.data : null;
  const live = current?.execution_mode === "live_paper" ? current : null;
  function compareMode(id: string) {
    return subscriptions.data?.items.find((item) => item.id === id)
      ?.execution_mode === "live_paper"
      ? "live"
      : "paper";
  }
  return (
    <>
      {session.error ? (
        <Failure error={session.error} retry={() => void session.refetch()} />
      ) : (
        <>
          {!liveOnly && <LiveClock session={live} />}
          {!liveOnly && <HistoricalClock
            session={current?.execution_mode === "live_paper" ? null : current}
            switching={Boolean(live)}
          />}
        </>
      )}
      <section className="panel market-table">
        <h2>My strategies</h2>
        {onCompare && (
          <button
            type="button"
            disabled={comparable.length !== INTELLIGENCE_UI.pairSize}
            onClick={() => {
              const [left, right] = comparable;
              if (left && right) onCompare(left, right, compareMode(left));
            }}
          >
            Compare selected in Guardian
          </button>
        )}
        <p className="muted">
          Pausing cancels pending orders. Open positions continue to receive
          market marks while the session advances.
        </p>
        {subscriptions.error ? (
          <Failure
            error={subscriptions.error}
            retry={() => void subscriptions.refetch()}
          />
        ) : !subscriptions.data ? (
          <Loading />
        ) : subscriptions.data.items.length === ZERO ? (
          <p>Subscribe to an algorithm in Algo Marketplace.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Strategy</th>
                <th>Status</th>
                <th>Allocated capital</th>
                <th>Equity</th>
                <th>Net P&L</th>
                <th>Contracts</th>
                <th>Controls</th>
              </tr>
            </thead>
            <tbody>
              {subscriptions.data.items.map((item) => (
                <tr key={item.id}>
                  <th scope="row">
                    {onCompare && item.status === "running" && (
                      <input
                        type="checkbox"
                        aria-label={`Compare ${item.name}`}
                        checked={compareIds.includes(item.id)}
                        disabled={
                          !compareIds.includes(item.id) &&
                          comparable.length >= INTELLIGENCE_UI.pairSize
                        }
                        onChange={() =>
                          setCompareIds(
                            compareIds.includes(item.id)
                              ? comparable.filter((key) => key !== item.id)
                              : [...comparable, item.id],
                          )
                        }
                      />
                    )}
                    <button type="button" onClick={() => setSelected(item.id)}>
                      {item.name}
                    </button>
                    <div className="muted">
                      {item.source_type} · {item.instrument}
                      {item.execution_mode === "live_paper" && " · Live paper"}
                    </div>
                    {item.latest_signal && (
                      <small>Last signal {item.latest_signal.side} · {time(item.latest_signal.ts)}</small>
                    )}
                  </th>
                  <td>{item.status}</td>
                  <td>
                    {currency.format(item.allocated_capital)}
                    {item.released && " released"}
                  </td>
                  <td>
                    {currency.format(
                      item.latest?.equity ?? item.allocated_capital,
                    )}
                  </td>
                  <td>
                    {currency.format(
                      (item.latest?.equity ?? item.allocated_capital) -
                        item.allocated_capital,
                    )}
                  </td>
                  <td>{number(item.latest?.contracts ?? ZERO)}</td>
                  <td>
                    <InstanceActions instance={item} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      {selected && (
        <>
          {onCompare && (
            <button
              type="button"
              onClick={() =>
                onCompare(selected, undefined, compareMode(selected))
              }
            >
              Compare in Guardian
            </button>
          )}
          <PaperInstanceDetail key={selected} id={selected} />
        </>
      )}
    </>
  );
}

export function PaperPortfolio() {
  const account = useQuery({
    queryKey: [...PAPER_QUERY, "account"],
    queryFn: ({ signal }) => paperApi.account(signal),
    refetchInterval: POLL_MS,
  });
  if (account.error)
    return (
      <Failure error={account.error} retry={() => void account.refetch()} />
    );
  if (!account.data) return <Loading />;
  const value = account.data;
  const balances = [
    ["Initial paper capital", value.initial_capital],
    ["Unallocated capital", value.unallocated],
    ["Allocated principal", value.allocated_capital],
    ["Current allocated strategy equity", value.active_strategy_equity],
    ["Manual capital reserved", value.manual_reserved ?? ZERO],
    ["Manual position equity", value.manual_equity ?? ZERO],
    ["Realized P&L before fees", value.realized_pnl],
    ["Unrealized P&L", value.unrealized_pnl],
    ["Fees", value.fees],
    ["Transaction costs", value.transaction_costs],
  ] as const;
  return (
    <>
      <section className="panel portfolio-balances">
        <h3>
          {value.execution_mode === "live_paper"
            ? "Live Paper Trading"
            : "Historical Paper Replay"}{" "}
          balances
        </h3>
        <div className="risk-lead">
          <span className="muted">Account equity</span>
          <strong className="big-number">
            {currency.format(value.equity)}
          </strong>
        </div>
        <p className="muted">
          Simulated account · {number(value.active_strategies)} active
          strategies · funding excluded
        </p>
        <dl className="market-metrics">
          {balances.map(([label, amount]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{currency.format(amount)}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section className="panel market-table">
        <h3>Open positions by strategy</h3>
        {value.positions.length === ZERO ? (
          <p>No open paper positions.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Strategy</th>
                <th>Instrument</th>
                <th>Contracts</th>
                <th>Position notional</th>
                <th>Unrealized P&L</th>
              </tr>
            </thead>
            <tbody>
              {value.positions.map((p) => (
                <tr key={p.strategy_instance_id}>
                  <th scope="row">{p.name}</th>
                  <td>{p.instrument}</td>
                  <td>{number(p.contracts)}</td>
                  <td>{currency.format(p.notional)}</td>
                  <td>{currency.format(p.unrealized_pnl)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
