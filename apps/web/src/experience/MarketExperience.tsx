import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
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
  const market = useFrame();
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
        {f?.observed === false ? "Market Simulation" : "Market Replay"}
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
  const [page, setPage] = useState<Page>("Markets");
  const [settings, showSettings] = useState(false);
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
  function go(p: Page) {
    setPage(p);
    showSettings(false);
    showManual(false);
    window.scrollTo({ top: 0 });
  }
  async function manualTrade() {
    try {
      await experience.control("pause");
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
        <nav aria-label="Primary">
          {pages.map((p) => (
            <button
              key={p}
              aria-current={
                !settings && !manual && page === p ? "page" : undefined
              }
              onClick={() => go(p)}
            >
              {p}
            </button>
          ))}
        </nav>
        <button
          className="desk-switch"
          onClick={() => {
            showSettings(!settings);
            showManual(false);
          }}
        >
          Kill switch · {config.data ? (locked ? "on" : "off") : "checking"}
        </button>
      </header>
      <main id="market-main">
        <Transport />
        <ActionError error={error} />
        {settings ? (
          <>
            {config.data && <SettingsScreen settings={config.data} />}
            <Panel title="Paper simulation">
              <p>Start a fresh paper account and rewind the market replay.</p>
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
        ) : manual ? (
          <>
            <h1>
              Manual <em>paper trade.</em>
            </h1>
            <p>Market paused for order review.</p>
            <PaperTrade
              kill={locked}
              openStrategies={() => go("My strategies")}
            />
          </>
        ) : page === "Markets" ? (
          <MarketCanvas go={go} />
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
        <button onClick={() => void manualTrade()}>Manual paper trade</button>
        <a href="/chart-license.txt">Chart license</a>
      </footer>
    </div>
  );
}
