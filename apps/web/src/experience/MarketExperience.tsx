import { DecisionExplorer } from "./DecisionExplorer";
import { DeltaDemoStatus } from "./ConnectedDemo";
import {
  HistoricalMarketLibrary,
  LiveMarketPanel,
  LiveSourceStatus,
  LiveValuation,
} from "./MarketProviders";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Marketplace } from "../screens/Marketplace";
import { TradingBot } from "../screens/TradingBot";
import { MyStrategies, PaperPortfolio } from "../screens/HistoricalPaper";
import { Intelligence } from "../screens/Intelligence";
import type { CompareSeed } from "../api/intelligence";
import { PaperRiskPanel } from "../screens/PaperTrade";
import { api, liveMarketSelected } from "../api/client";
import { SettingsScreen } from "../screens/Settings";
import { PaperTrade } from "../screens/PaperTrade";
import { ActionError, Confirm, Panel } from "../components/DeskUI";
import { MarketCanvas } from "./MarketCanvas";
import { BotStudio, StrategyShelf } from "./Strategies";
import { StrategyBook } from "./Book";
import { GuardianBook } from "./GuardianBook";
import { experience, useFrame, type Page } from "./api";
import "./experience.css";
const pages: Page[] = [
  "Markets",
  "Marketplace",
  "Build a bot",
  "My strategies",
  "Guardian",
];
function Transport() {
  const q = useQueryClient();
  const market = useFrame(({ state, as_of, observed, speed }) => ({
    state,
    as_of,
    observed,
    speed,
  }));
  const controls = useMutation({
    mutationFn: ({
      action,
      speed,
    }: {
      action: "play" | "pause" | "speed";
      speed?: number;
    }) => experience.control(action, speed),
    onSuccess: () => q.invalidateQueries({ queryKey: ["experience", "frame"] }),
  });
  const f = market.data;
  return (
    <div className="transport">
      <span className="source-tag">
        <i />
        {!f
          ? "Connecting…"
          : f.observed
            ? "Recorded candles"
            : "Synthetic candles"}
      </span>
      {f && (
        <>
          <time>
            {new Date(f.as_of * 1000)
              .toISOString()
              .slice(0, 16)
              .replace("T", " ")}{" "}
            UTC · simulation clock
          </time>
          <button
            disabled={controls.isPending}
            onClick={() =>
              controls.mutate({
                action: f.state === "playing" ? "pause" : "play",
              })
            }
          >
            {f.state === "playing" ? "Ⅱ Pause" : "▶ Resume"}
          </button>
          <select
            aria-label="Playback speed"
            value={f.speed}
            disabled={controls.isPending}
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
          </select>
        </>
      )}
      <ActionError error={controls.error} />
    </div>
  );
}
export function MarketExperience() {
  const live = liveMarketSelected();
  const connected =
    new URLSearchParams(location.search).get("market") === "connected";
  const [explore, setExplore] = useState(false);
  const lab =
    new URLSearchParams(window.location.search).get("market") === "synthetic";
  const [compare, setCompare] = useState<CompareSeed>();
  const [marketView, setMarketView] = useState<"replay" | "library">(() =>
    new URLSearchParams(location.search).get("view") === "library"
      ? "library"
      : "replay",
  );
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
  const destinations = lab || connected ? pages.filter((p) => p === "Markets") : pages;
  function go(p: Page) {
    setPage(p);
    setExplore(false);
    showSettings(false);
    showManual(false);
    window.scrollTo({ top: 0 });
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
            <option key={p} value={p}>{p === "Build a bot" ? "Trading Bot" : p}</option>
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
          <label className="workspace-environment">
            Environment
            <select
              aria-label="Market environment"
              value={
                live
                  ? "live"
                  : lab
                    ? "synthetic"
                    : connected
                      ? "connected"
                      : "replay"
              }
              onChange={(e) => location.assign("?market=" + e.target.value)}
            >
              <option value="live">Live Paper</option>
              <option value="replay">Historical Replay</option>
              <option value="synthetic">Synthetic Simulation</option>
              <option value="connected">Connected Demo</option>
            </select>
          </label>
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
        <div className="market-utility">

          {live ? (
            <LiveSourceStatus />
          ) : lab ? (
            <span>Model-generated scenarios · Isolated paper ledger</span>
          ) : connected ? (
            <span>Private · Delta India testnet</span>
          ) : (
            <Transport />
          )}
          {!live &&
            !lab &&
            !connected &&
            !settings &&
            !manual &&
            !explore &&
            page === "Markets" && (
              <button
                onClick={() =>
                  setMarketView(marketView === "library" ? "replay" : "library")
                }
              >
                {marketView === "library" ? "← Markets" : "Market Lab ↗"}
              </button>
            )}
          {!lab &&
            !connected &&
            !settings &&
            !manual &&
            page === "Guardian" && (
              <button
                aria-pressed={explore}
                onClick={() => setExplore(!explore)}
              >
                Decision Explorer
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
              {!live && !lab && !connected && (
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
        ) : live ? (
          page === "Markets" ? (
            <LiveMarketPanel
              trade={manualTrade}
              marketplace={() => go("Marketplace")}
              bot={() => go("Build a bot")}
              strategies={() => go("My strategies")}
            />
          ) : page === "Marketplace" ? (
            <Marketplace
              onCompare={(id) => {
                setCompare({ mode: "backtest", id });
                go("Guardian");
              }}
            />
          ) : page === "Build a bot" ? (
            <TradingBot
              onCompare={(id) => {
                setCompare({ mode: "backtest", id });
                go("Guardian");
              }}
            />
          ) : page === "My strategies" ? (
            <>
              <LiveValuation />
              <PaperPortfolio />
              <MyStrategies
                liveOnly
                onCompare={(id, otherId) => {
                  setCompare({ mode: "live", id, otherId });
                  go("Guardian");
                }}
              />
            </>
          ) : (
            <>
              <h1>Guardian</h1>
              <PaperRiskPanel />
              <details open={compare ? true : undefined}>
                <summary>Strategy intelligence</summary>
                <Intelligence seed={compare ?? { mode: "live", id: "" }} />
              </details>
              <details>
                <summary>Portfolio marks</summary>
                <LiveValuation />
              </details>
            </>
          )
        ) : page === "Markets" ? (
          <>
            {marketView === "library" ? (
              <HistoricalMarketLibrary />
            ) : (
              <MarketCanvas go={go} trade={manualTrade} />
            )}
          </>
        ) : page === "Marketplace" ? (
          <StrategyShelf done={() => go("My strategies")} locked={locked} />
        ) : page === "Build a bot" ? (
          <BotStudio done={() => go("My strategies")} locked={locked} />
        ) : page === "My strategies" ? (
          <StrategyBook />
        ) : (
          <GuardianBook locked={locked} />
        )}
      </main>
      <footer>
        <span>Guardian · Paper trading · Not financial advice.</span>
        {!lab && !connected && (
          <button onClick={() => void manualTrade()}>Manual paper trade</button>
        )}
        <a href="/chart-license.txt">Chart license</a>
      </footer>
    </div>
  );
}
