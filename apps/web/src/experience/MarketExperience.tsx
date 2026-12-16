import { restoreScenarioContext } from "./PortfolioScenarios";
import { DecisionExplorer } from "./DecisionExplorer";
import { DeltaDemoStatus } from "./ConnectedDemo";
import { HistoricalMarketLibrary, LiveSourceStatus } from "./MarketProviders";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Marketplace } from "../screens/Marketplace";
import { TradingBot } from "../screens/TradingBot";
import { Intelligence } from "../screens/Intelligence";
import { api, liveMarketSelected, request } from "../api/client";
import { paperApi } from "../api/paper";
import { SettingsScreen } from "../screens/Settings";
import { PaperTrade } from "../screens/PaperTrade";
import { ActionError, Confirm, Panel } from "../components/DeskUI";
import { MarketCanvas } from "./MarketCanvas";
import { StrategyBook } from "./Book";
import { GuardianBook } from "./GuardianBook";
import { cash, experience, useFrame, type Frame, type Page } from "./api";
import { MarketTimeline, openMarketClock } from "./MarketTimeline";
import "./experience.css";
const pages: Page[] = [
  "Markets",
  "Marketplace",
  "Build a bot",
  "My strategies",
  "Guardian",
];
function Transport({
  rehearsal,
  page,
}: {
  rehearsal?: string | null;
  page: Page;
}) {
  const q = useQueryClient();
  const market = useFrame();
  const controls = useMutation({
    mutationFn: ({
      action,
      speed,
    }: {
      action: "play" | "pause" | "speed" | "step" | "fast";
      speed?: number;
    }) =>
      rehearsal
        ? request<Pick<Frame, "state" | "as_of" | "speed">>(
            `/timeline/runs/${encodeURIComponent(rehearsal)}/control`,
            {
              action,
              speed: speed ?? 1,
            },
          )
        : experience.control(
            action === "step" || action === "fast" ? "pause" : action,
            speed,
          ),
    onSuccess: (result) => {
      if (
        rehearsal &&
        result &&
        typeof result === "object" &&
        "state" in result
      ) {
        const state = result as Pick<Frame, "state" | "as_of" | "speed">;
        q.setQueryData<Frame>(
          ["experience", "frame"],
          (previous) =>
            previous && {
              ...previous,
              state: state.state,
              speed: state.speed,
            },
        );
      }
      return q.invalidateQueries({ queryKey: ["experience", "frame"] });
    },
    onError: () => q.invalidateQueries({ queryKey: ["experience", "frame"] }),
  });
  const rewind = useMutation({
    mutationFn: ({
      at,
      autoplay,
    }: {
      at?: number;
      review?: boolean;
      autoplay?: boolean;
    }) =>
      request<{ key: string }>(
        `/timeline/runs/${encodeURIComponent(rehearsal ?? "")}/rewind${at ? `?at=${at}` : autoplay ? "?autoplay=true" : ""}`,
        {},
      ),
    onSuccess: ({ key }, { review }) =>
      openMarketClock(review ? "Guardian" : page, key, review),
  });
  const f = market.data;
  return (
    <div className="transport timeline-transport">
      <span className="source-tag">
        <i />
        {f
          ? f.observed
            ? "REPLAY · Recorded candles"
            : "REPLAY · Synthetic"
          : "Connecting…"}
      </span>
      {f && (
        <>
          <time>{marketTime(f.as_of)}</time>
          {f.scenario && <strong>{f.scenario}</strong>}
          {f.start !== undefined && f.end !== undefined && (
            <label className="timeline-progress">
              <span>
                {marketTime(f.start)} – {marketTime(f.end)}
              </span>
              <progress
                aria-label="Replay progress"
                max={f.end - f.start}
                value={f.as_of - f.start}
              />
            </label>
          )}
          <button
            disabled={
              controls.isPending ||
              rewind.isPending ||
              (f.state === "completed" && !rehearsal)
            }
            onClick={() => {
              if (f.state === "completed") rewind.mutate({ autoplay: true });
              else
                controls.mutate({
                  action: f.state === "playing" ? "pause" : "play",
                });
            }}
          >
            {f.state === "playing"
              ? "Pause"
              : f.state === "completed"
                ? "Play again"
                : "Play"}
          </button>
          <select
            aria-label="Playback speed"
            value={f.speed}
            disabled={controls.isPending || f.state === "completed"}
            onChange={(e) =>
              controls.mutate({
                action: "speed",
                speed: Number(e.target.value),
              })
            }
          >
            {[1, 5, 10].map((n) => (
              <option value={n} key={n}>
                {n}×
              </option>
            ))}
            {f.speed > 10 && (
              <option value={f.speed} disabled>
                Fast
              </option>
            )}
          </select>
          {rehearsal && (
            <details className="timeline-tools">
              <summary>Replay controls</summary>
              <button
                disabled={controls.isPending || f.state !== "paused"}
                onClick={() => controls.mutate({ action: "step" })}
              >
                Step one candle
              </button>
              <button
                disabled={controls.isPending || f.state === "completed"}
                onClick={() => controls.mutate({ action: "fast" })}
              >
                Fast-forward
              </button>
              <button
                disabled={rewind.isPending}
                onClick={() => rewind.mutate({})}
              >
                Rewind to start
              </button>
            </details>
          )}
        </>
      )}
      {f?.state === "completed" && (
        <details className="timeline-summary" open>
          <summary>
            Rehearsal complete · {f.signals ?? 0} signals · {f.fills ?? 0}{" "}
            simulated fills
          </summary>
          <p>
            Closing equity {cash(f.account.equity)} · Total P&amp;L{" "}
            {cash(f.account.equity - f.account.initial_capital)} · Realized
            before fees {cash(f.account.realized_pnl)}
          </p>
          {f.signals === 0 && (
            <p>No strategy signals in this window. Try another range.</p>
          )}
          <div className="timeline-event-groups">
            <EventList
              title="Shared directional exposure"
              entries={f.overlap_events?.map(
                ({ ts, instrument, strategies, gross }) => ({
                  ts,
                  label: `${instrument} · ${strategies} strategies · ${cash(gross)} gross`,
                }),
              )}
              inspect={(ts) => rewind.mutate({ at: ts })}
              review={(ts) => rewind.mutate({ at: ts, review: true })}
              busy={rewind.isPending}
            />
            <EventList
              title="Candle-level equity losses"
              entries={f.risk_events?.map(({ ts, loss }) => ({
                ts,
                label: cash(loss),
              }))}
              inspect={(ts) => rewind.mutate({ at: ts })}
              review={(ts) => rewind.mutate({ at: ts, review: true })}
              busy={rewind.isPending}
            />
            <EventList
              title="Modeled risk checkpoints"
              entries={f.risk_checkpoints?.map(({ ts, es95, level }) => ({
                ts,
                label: `${cash(es95)} expected shortfall · ${level}`,
              }))}
              inspect={(ts) => rewind.mutate({ at: ts })}
              review={(ts) => rewind.mutate({ at: ts, review: true })}
              busy={rewind.isPending}
            />
          </div>
        </details>
      )}
      <ActionError error={controls.error ?? rewind.error ?? market.error} />
    </div>
  );
}
function marketTime(ts: number) {
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
    timeZoneName: "short",
  }).format(ts * 1000);
}

function EventList({
  title,
  entries,
  inspect,
  review,
  busy,
}: {
  title: string;
  entries?: { ts: number; label: string }[];
  inspect: (ts: number) => void;
  review: (ts: number) => void;
  busy: boolean;
}) {
  return (
    <details>
      <summary>{title}</summary>
      {entries?.length ? (
        entries.map(({ ts, label }) => (
          <div key={ts + label}>
            <button disabled={busy} onClick={() => inspect(ts)}>
              {marketTime(ts)} · {label}
            </button>
            <button disabled={busy} onClick={() => review(ts)}>
              Review reductions
            </button>
          </div>
        ))
      ) : (
        <p>No events recorded.</p>
      )}
    </details>
  );
}

export function MarketExperience() {
  const live = liveMarketSelected();
  const rehearsal = new URLSearchParams(location.search).get("rehearsal");
  const connected =
    new URLSearchParams(location.search).get("market") === "connected";
  const [explore, setExplore] = useState(false);
  const lab =
    new URLSearchParams(window.location.search).get("market") === "synthetic";
  const [compare, setCompare] = useState<string>();
  const [page, setPage] = useState<Page>(
    () =>
      pages.find(
        (p) => p === new URLSearchParams(location.search).get("workspace"),
      ) ?? "Markets",
  );
  const [settings, showSettings] = useState(false);
  const [ticketSymbol, setTicketSymbol] = useState<"BTCUSD" | "ETHUSD">(
    "BTCUSD",
  );
  const [manual, showManual] = useState(false);
  const [error, setError] = useState<unknown>();
  const config = useQuery({
    queryKey: ["desk", "settings"],
    queryFn: ({ signal }) => api.settings(signal),
    refetchInterval: 3000,
  });
  const [confirmReset, setConfirmReset] = useState(false);
  const [resetDone, setResetDone] = useState(false);
  const queryClient = useQueryClient();
  const reset = useMutation({
    mutationFn: experience.reset,
    onSuccess: async () => {
      await queryClient.resetQueries();
      setConfirmReset(false);
      setResetDone(true);
    },
  });
  const locked = !config.data || config.data.kill_switch;
  const destinations =
    lab || connected ? pages.filter((p) => p === "Markets") : pages;
  function go(p: Page) {
    const url = new URL(location.href);
    url.searchParams.set("workspace", p);
    url.searchParams.delete("review");
    history.replaceState(null, "", url);
    setPage(p);
    setCompare(undefined);
    setExplore(false);
    showSettings(false);
    showManual(false);
    window.scrollTo({ top: 0 });
  }
  async function returnToLive() {
    if (rehearsal) {
      try {
        await request(
          `/timeline/runs/${encodeURIComponent(rehearsal)}/control`,
          { action: "pause" },
        );
      } catch {
        // The session may already be complete or have expired. The live ledger is independent.
      }
    }
    if (
      !new URLSearchParams(location.search).has("scenario") ||
      !restoreScenarioContext()
    )
      openMarketClock(page);
  }
  async function manualTrade(symbol: "BTCUSD" | "ETHUSD" = "BTCUSD") {
    try {
      setExplore(false);
      if (!live) await experience.control("pause");
      setTicketSymbol(symbol);
      showManual(true);
      showSettings(false);
    } catch (e) {
      setError(e);
    }
  }
  return (
    <div className="experience">
      <a className="skip-link" href="#market-main">
        Skip to content
      </a>
      <header>
        <button
          className="wordmark"
          onClick={() => go("Markets")}
          aria-label="Guardian markets"
        >
          <i />
          Guardian
        </button>
        <select
          aria-label="Navigate to workspace"
          className="v5-primary-select"

          value={settings || manual ? "" : page}
          onChange={(e) => go(e.target.value as Page)}
        >
          {(settings || manual) && (
            <option value="" disabled>
              {settings ? "Settings" : "Manual order"}
            </option>
          )}
          {destinations.map((p) => (
            <option key={p} value={p}>
              {p === "Build a bot" ? "Trading Bot" : p}
            </option>
          ))}
        </select>
        <nav aria-label="Primary">
          {destinations.map((p) => (
            <button
              key={p}
              aria-current={
                !settings && !manual && page === p ? "page" : undefined
              }
              onClick={() => go(p)}
            >
              {p === "Build a bot" ? "Trading Bot" : p}
            </button>
          ))}
        </nav>
        {!connected && <a href="?market=connected">Connected Demo</a>}
        {connected && (
          <button onClick={() => openMarketClock("Markets")}>Go Live</button>
        )}
        <button
          className="desk-switch"
          onClick={() => {
            setExplore(false);
            showSettings(!settings);
            showManual(false);
          }}
        >
          Settings {config.data && locked ? "· Kill switch on" : ""}
        </button>
      </header>
      <main id="market-main">
        <div className="market-utility market-context-bar">
          {live ? (
            <LiveSourceStatus />
          ) : lab ? (
            <span>Model-generated scenarios · Isolated paper ledger</span>
          ) : connected ? (
            <span>Private · Delta India testnet</span>
          ) : (
            <Transport rehearsal={rehearsal} page={page} />
          )}
          {!live && !lab && !connected && (
            <button onClick={() => void returnToLive()}>
              {new URLSearchParams(location.search).has("scenario")
                ? "Return to prior workspace"
                : "Return to Live"}
            </button>
          )}
          {live && !settings && !manual && <PortfolioRehearsal page={page} />}
          {live && page === "Markets" && !settings && !manual && (
            <MarketTimeline page={page} portfolio={false} />
          )}
        </div>
        <div className="workspace-tools">
          {" "}
          {!lab &&
            !connected &&
            !settings &&
            !manual &&
            page === "Guardian" && (
              <button
                aria-pressed={explore}
                onClick={() => setExplore(!explore)}
              >
                Manual counterfactual
              </button>
            )}
        </div>
        <ActionError error={error} />
        {settings ? (
          <>
            <h1>
              Desk <em>settings.</em>
            </h1>
            <div className="settings-layout">
              <section className="panel">
                <h2>Market data</h2>
                <p>
                  {live
                    ? "Delta India public feed"
                    : lab
                      ? "Isolated synthetic scenarios"
                      : "Configured replay session"}{" "}
                  · Simulated execution
                </p>
              </section>
              {config.data && <SettingsScreen settings={config.data} />}
              {!live && !lab && !connected && !rehearsal && (
                <Panel title="Paper simulation">
                  <p>
                    Start a fresh paper account and rewind the market replay.
                  </p>
                  <button
                    className="danger"
                    onClick={() => {
                      setResetDone(false);
                      reset.reset();
                      setConfirmReset(true);
                    }}
                  >
                    Reset paper simulation
                  </button>
                  {resetDone && (
                    <p role="status">
                      Paper account reset. Replay is paused at the start.
                    </p>
                  )}
                  <ActionError error={reset.error} />
                </Panel>
              )}
            </div>
            {confirmReset && (
              <Confirm
                title="Reset paper simulation?"
                label="Reset simulation"
                busy={reset.isPending}
                onCancel={() => setConfirmReset(false)}
                onConfirm={() =>
                  reset.mutate(undefined, {
                    onError: () => setConfirmReset(false),
                  })
                }
              >
                <p>
                  This clears the shared paper account’s positions,
                  subscriptions, fills and performance history. Saved bot drafts
                  and Guardian intervention receipts are kept.
                </p>
              </Confirm>
            )}
          </>
        ) : explore ? (
          <DecisionExplorer live={live} />
        ) : connected ? (
          <DeltaDemoStatus />
        ) : lab ? (
          <HistoricalMarketLibrary synthetic />
        ) : manual ? (
          <>
            <h1>
              Manual <em>paper trade.</em>
            </h1>
            <p>
              {live
                ? "Simulated order using the latest eligible finalized exchange candle."
                : "Market paused for order review."}
            </p>
            <PaperTrade
              initialSymbol={ticketSymbol}
              kill={locked}
              openStrategies={() => go("My strategies")}
            />
          </>
        ) : page === "Markets" ? (
          <MarketCanvas go={go} trade={manualTrade} />
        ) : page === "Marketplace" ? (
          <Marketplace
            onContinue={() => go("My strategies")}
            onCompare={(id) => {
              go("Guardian");
              setCompare(id);
            }}
          />
        ) : page === "Build a bot" ? (
          <TradingBot
            onContinue={() => go("My strategies")}
            onCompare={(id) => {
              go("Guardian");
              setCompare(id);
            }}
          />
        ) : page === "My strategies" ? (
          <StrategyBook
            analyze={() => go("Guardian")}
            rehearse={live ? <PortfolioRehearsal page={page} /> : undefined}
          />
        ) : (
          <GuardianBook
            choose={go}
            locked={locked}
            live={live}
            comparison={
              compare && (
                <Intelligence seed={{ mode: "backtest", id: compare }} />
              )
            }
          />
        )}
      </main>
      <footer>
        <span>Guardian · Paper trading · Not financial advice.</span>
        <a href="/chart-license.txt">Chart license</a>
      </footer>
    </div>
  );
}

function PortfolioRehearsal({ page }: { page: Page }) {
  const strategies = useQuery({
    queryKey: ["timeline", "active"],
    queryFn: ({ signal }) => paperApi.subscriptions(signal),
    refetchInterval: 3000,
  });
  return strategies.data?.items.some(
    ({ status }) => status === "running" || status === "paused",
  ) ? (
    <MarketTimeline page={page} portfolio />
  ) : null;
}
