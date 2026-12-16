import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { request } from "../api/client";
import { ComparisonChart } from "../components/ComparisonChart";
import { ActionError } from "../components/DeskUI";
import { cash, experience, pct, useFrame, type GuardianSnapshot } from "./api";

type Scenario = {
  label: string;
  category: string;
  start: number;
  end: number;
  checksum: string;
  observed: boolean;
  playable: boolean;
  instrument: string;
  reference?: string;
  prices: { ts: number; value: number }[];
};
const startKey = "guardian-scenario-return";
export function restoreScenarioContext() {
  const saved = sessionStorage.getItem(startKey);
  if (!saved) return false;
  const url = new URL(saved, location.origin);
  if (url.origin !== location.origin || url.pathname !== location.pathname)
    return false;
  sessionStorage.removeItem(startKey);
  location.assign(url);
  return true;
}

export function PortfolioScenarios({
  book,
  choose,
  intelligence,
}: {
  book: GuardianSnapshot;
  choose: (page: "Marketplace" | "Build a bot") => void;
  intelligence: () => void;
}) {
  const params = new URLSearchParams(location.search);
  const scenario = params.get("scenario"),
    source = params.get("rehearsal");
  const [selected, select] = useState<Scenario>();
  const frame = useFrame(undefined, !!scenario).data;
  const library = useQuery({
    queryKey: ["portfolio-scenario-events"],
    queryFn: () =>
      request<{ items: Scenario[] }>("/experience/historical-library"),
    enabled: !scenario,
  });
  const relationships = useQuery({
    queryKey: ["scenario-return-relationships", source],
    queryFn: () =>
      experience.relationships("pearson", 30, undefined, undefined, 5),
    enabled: !!scenario && frame?.state === "completed",
  });
  const start = useMutation({
    mutationFn: ({ event, fast }: { event: Scenario; fast: boolean }) =>
      request<{ key: string }>("/timeline/start", {
        portfolio: true,
        event: event.checksum,
        fast,
        source_run:
          source ?? (params.get("market") === "replay" ? "recorded" : null),
      }),
    onSuccess: ({ key }, { event }) => {
      const previous = new URL(location.href);
      previous.searchParams.set("guardian_view", "scenarios");
      sessionStorage.setItem(startKey, previous.pathname + previous.search);
      const url = new URL(location.href);
      url.searchParams.set("market", "replay");
      url.searchParams.set("workspace", "Guardian");
      url.searchParams.set("rehearsal", key);
      url.searchParams.set("scenario", event.label);
      url.searchParams.delete("review");
      location.assign(url);
    },
  });
  const strategies = book.instances.filter(
    (s) =>
      ["running", "paused"].includes(s.status) ||
      s.last_action === "session_complete",
  );
  if (scenario) {
    const equity =
      frame?.scenario_curve ??
      book.curve.map((m) => ({
        ts: m.ts,
        value: m.equity,
        drawdown: m.drawdown,
      }));
    const account = frame?.account ?? book.account;
    const complete = frame?.state === "completed";
    const worst = equity.reduce((v, p) => Math.max(v, p.drawdown), 0);
    const peak = frame?.risk_checkpoints?.[0];
    return (
      <section className="guardian-stack">
        <div className="g-insight">
          <h2>{frame?.scenario ?? "Historical scenario"}</h2>
          <p>
            {frame?.state === "completed"
              ? "Historical portfolio result"
              : "Historical portfolio test · use the market controls above"}
          </p>
        </div>
        <div className="balance-strip">
          <div>
            <small>Simulated portfolio P&amp;L</small>
            <strong>{cash(account.equity - account.initial_capital)}</strong>
          </div>
          <div>
            <small>
              Maximum drawdown
              {frame?.state !== "completed" ? " · recent marks" : ""}
            </small>
            <strong>{pct(worst)}</strong>
          </div>
          <div>
            <small>Simulated fills</small>
            <strong>{frame?.fills ?? 0}</strong>
          </div>
          <div>
            <small>Highest sampled tail loss</small>
            <strong>{peak ? cash(peak.es95) : "—"}</strong>
          </div>
        </div>
        <p>
          {Object.entries(frame?.market_returns ?? {})
            .map(([asset, value]) => `${asset} ${pct(value)}`)
            .join(" · ")}
        </p>
        <p>
          {frame?.overlap_events?.length
            ? "The portfolio held shared directional exposure. Use the timeline event list to inspect a position reduction."
            : "Shared exposure events are summarized when the run completes."}
        </p>
        <div className="g-two">
          <ComparisonChart
            key={complete ? "completed" : "playback"}
            fullWindow={complete}
            height={225}
            unit="price"
            label="Recorded BTC closes, USD"
            series={[
              {
                label: "BTC",
                color: "#356c92",
                points:
                  frame?.assets.BTCUSD?.raw_candles?.map((p) => ({
                    ts: p.time,
                    value: p.close,
                  })) ?? [],
              },
            ]}
          />
          <ComparisonChart
            key={complete ? "equity-completed" : "equity-playback"}
            fullWindow={complete}
            height={225}
            unit="equity"
            startingEquity={account.initial_capital}
            label="Scenario portfolio equity, USD"
            series={[{ label: "Portfolio", color: "#008774", points: equity }]}
          />
        </div>
        {relationships.data?.pairs.some((pair) => pair.value !== null) && (
          <div className="g-panel">
            <h3>Strategy return relationships</h3>
            {[...relationships.data.pairs]
              .filter((pair) => pair.value !== null)
              .sort((a, b) => Math.abs(b.value ?? 0) - Math.abs(a.value ?? 0))
              .slice(0, 3)
              .map((pair) => (
                <p key={pair.left + pair.right}>
                  {book.names[pair.left] ?? "Strategy"} ×{" "}
                  {book.names[pair.right] ?? "Strategy"} ·{" "}
                  {pair.value?.toFixed(2)} correlation · {pair.count} aligned
                  returns
                </p>
              ))}
          </div>
        )}
        <button onClick={intelligence}>Review strategy relationships</button>
        <p>
          Reduction previews compare current and projected modeled risk at the
          selected candle. They do not estimate full-run intervention P&amp;L.
        </p>
      </section>
    );
  }
  return (
    <section className="guardian-stack">
      <div className="g-insight">
        <h2>Market Scenarios</h2>
        <p>
          See how your algorithms would have traded during recorded market
          events.
        </p>
      </div>
      <section className="g-panel">
        <h3>Current portfolio</h3>
        {strategies.length ? (
          <>
            <ul>
              {strategies.map((s) => (
                <li key={s.id}>
                  {s.name} · {s.instrument} · {cash(s.allocated_capital)}
                </li>
              ))}
            </ul>
            <small>
              Starts flat with {cash(book.account.initial_capital)} in simulated
              capital and a {cash(book.budget)} modeled risk limit.
            </small>
          </>
        ) : (
          <div className="g-controls">
            <p>Activate strategies to test a portfolio.</p>
            <button onClick={() => choose("Marketplace")}>
              Explore Marketplace
            </button>
            <button onClick={() => choose("Build a bot")}>
              Open Trading Bot
            </button>
          </div>
        )}
      </section>
      {library.isPending && <p role="status">Loading recorded events…</p>}
      {library.data &&
        !library.data.items.some((e) => e.observed && e.playable) && (
          <p>No verified event recordings available.</p>
        )}
      <div className="strategy-shelf">
        {library.data?.items
          .filter((e) => e.observed && e.playable)
          .map((event) => (
            <article className="listed-strategy" key={event.checksum}>
              <small>
                {new Date(event.start * 1000).toLocaleDateString("en-GB", {
                  timeZone: "UTC",
                })}{" "}
                UTC · {event.instrument} recording
              </small>
              <h3>{event.label}</h3>
              <p>
                {event.category} · aligned candles are checked for each
                portfolio instrument.
              </p>
              <ComparisonChart
                compact
                height={75}
                label={event.label + " recorded prices"}
                series={[
                  {
                    label: event.instrument,
                    color: "#356c92",
                    points: event.prices,
                  },
                ]}
              />
              <button
                disabled={!strategies.length || start.isPending}
                onClick={() => select(event)}
              >
                Test My Portfolio
              </button>
              {selected?.checksum === event.checksum && (
                <div className="g-controls">
                  <button
                    disabled={start.isPending}
                    onClick={() => start.mutate({ event, fast: true })}
                  >
                    Analyze Scenario
                  </button>
                  <button
                    disabled={start.isPending}
                    onClick={() => start.mutate({ event, fast: false })}
                  >
                    Watch Replay
                  </button>
                </div>
              )}
            </article>
          ))}
      </div>
      {start.isPending && (
        <p role="status">
          Checking finalized candles and preparing the portfolio…
        </p>
      )}
      <ActionError error={start.error ?? library.error} />
    </section>
  );
}
