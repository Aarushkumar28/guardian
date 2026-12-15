import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MyStrategies, PaperPortfolio } from "./screens/HistoricalPaper";

const session = {
  simulated: true,
  id: "session",
  start: 1781395200,
  end: 1781481600,
  cursor: 1781396400,
  status: "paused",
  speed: 1,
  datasets: { BTCUSD: "btc", ETHUSD: "eth" },
};
const latest = {
  equity: 10035.5,
  contracts: 4,
  realized_pnl: 0,
  unrealized_pnl: 36,
};
let status = "subscribed";
const instance = () => ({
  simulated: true,
  id: "alpha",
  name: "AlphaTrend BTC",
  source_type: "MARKETPLACE",
  instrument: "BTCUSD",
  allocated_capital: 10000,
  latest,
  last_evaluated: 1781396400,
  latest_signal: null,
  status,
  released: false,
});
function mount(portfolio = false, liveEnabled = false) {
  status = "subscribed";
  let live = false;
  const activeLive = {
    ...session,
    execution_mode: "live_paper",
    end: null,
    market: { BTCUSD: { close: 50000 }, ETHUSD: { close: 1500 } },
  };
  const mock = vi.fn(async (path: string, init?: RequestInit) => {
    let body: unknown;
    if (path.endsWith("/live-paper/status")) {
      body = {
        simulated: true,
        enabled: liveEnabled,
        state: live ? "gap" : "idle",
        session_id: live ? session.id : null,
        missing_candle_open: live ? session.cursor : null,
      };
    } else if (path.endsWith("/live-paper/session")) {
      live = true;
      body = activeLive;
    } else if (path.endsWith("/subscriptions/alpha/control")) {
      const { action } = JSON.parse(String(init?.body)) as { action: string };
      status =
        {
          start: "running",
          pause: "paused",
          resume: "running",
          stop: "stopped",
        }[action] ?? status;
      body = instance();
    } else if (path.endsWith("/subscriptions")) {
      body = { simulated: true, items: [instance()] };
    } else if (path.endsWith("/datasets")) {
      body = { simulated: true, items: { BTCUSD: [], ETHUSD: [] } };
    } else if (path.endsWith("/session")) {
      body = live ? activeLive : session;
    } else if (path.endsWith("/account")) {
      body = {
        simulated: true,
        equity: 50035.5,
        unallocated: 40000,
        allocated_capital: 10000,
        active_strategy_equity: 10035.5,
        initial_capital: 50000,
        realized_pnl: 0,
        unrealized_pnl: 36,
        fees: 0.5,
        transaction_costs: 0.5,
        active_strategies: 1,
        positions: [
          {
            name: "AlphaTrend BTC",
            strategy_instance_id: "position",
            instrument: "BTCUSD",
            contracts: 4,
            notional: 2500,
            unrealized_pnl: 36,
          },
        ],
      };
    }
    return new Response(JSON.stringify(body), { status: 200 });
  });
  vi.stubGlobal("fetch", mock);
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      {portfolio ? <PaperPortfolio /> : <MyStrategies />}
    </QueryClientProvider>,
  );
  return mock;
}
afterEach(() => vi.unstubAllGlobals());

it("uses persisted lifecycle state for start, pause, resume and explicit retain stop", async () => {
  const calls = mount();
  fireEvent.click(await screen.findByRole("button", { name: /^Start$/ }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Pause strategy" }),
  );
  fireEvent.click(await screen.findByRole("button", { name: /^Resume$/ }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Stop and retain" }),
  );
  expect(await screen.findByText("stopped")).toBeTruthy();
  expect(
    calls.mock.calls.some(([, init]) =>
      String(init?.body).includes('"policy":"retain"'),
    ),
  ).toBe(true);
  expect(screen.getByText("$10,035.50")).toBeTruthy();
});
it("displays actual simulated portfolio equity and attributed positions", async () => {
  mount(true);
  expect(await screen.findByText("$50,035.50")).toBeTruthy();
  expect(screen.getByText("$2,500.00")).toBeTruthy();
  expect(screen.getByText(/Historical Paper Replay/)).toBeTruthy();
});

it("starts the live paper clock and displays a missing finalized candle without replay controls", async () => {
  mount(false, true);
  expect(await screen.findByText("Ready to start")).toBeTruthy();
  fireEvent.click(
    await screen.findByRole("button", { name: "Start live paper session" }),
  );
  expect(await screen.findByText(/Waiting for missing candle/)).toBeTruthy();
  expect(screen.getByText(/BTCUSD \$50,000/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Step forward" })).toBeNull();
  expect(screen.getByText(/simulated orders and fills/i)).toBeTruthy();
});
