import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Marketplace } from "./screens/Marketplace";

vi.mock("./components/EquityCurve", () => ({
  EquityCurve: ({ points }: { points: unknown[] }) => (
    <div>Equity points {points.length}</div>
  ),
}));

const strategy = {
  strategy_id: "alpha-trend-btc",
  strategy_version: "1.0.0",
  name: "AlphaTrend BTC",
  source_type: "marketplace",
  instrument: "BTCUSD",
  resolution: "5m",
  indicator: "EMA",
  entry: "Fixture entry",
  exit: "Fixture exit",
  sizing: "Fixture sizing",
  warmup_bars: 50,
};
const report = {
  id: "dataset-fixture",
  exchange: "Delta Exchange India",
  request: { start: 1781395200, end: 1796947200 },
  finalized_end: 1796947200,
  observations: 51840,
  expected: 51840,
  validation_failures: 0,
  missing: [],
  source_endpoint: "https://api.india.delta.exchange/v2/history/candles",
  retrieved_at: "2026-12-11T09:22:01Z",
  contract: { multiplier: 0.001, lot: 1, tick: 0.5, settlement: "USD" },
};
const detail = {
  simulated: true,
  strategy,
  datasets: [report],
  defaults: {
    fast: 20,
    slow: 50,
    initial_capital: 10000,
    allocation: 0.25,
    fee_bps: 5,
    slippage_bps: 2,
  },
};
const metrics = {
  initial_equity: 10000,
  ending_equity: 9234.56,
  net_pnl: -765.44,
  total_return: -0.076544,
  max_drawdown: 0.1,
  completed_trades: 1,
  win_rate: 0,
  fees: 10,
  slippage_cost: 5,
  transaction_costs: 15,
  realized_pnl: -755.44,
  unrealized_pnl: 0,
  exposure_seconds: 3600,
  exposure_fraction: 0.25,
  return_observations: 51,
  annualized_volatility: null,
  sharpe: null,
};
const response = (value: unknown, status = 200) =>
  new Response(JSON.stringify(value), { status });

function mount() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <Marketplace />
    </QueryClientProvider>,
  );
}

function network(reject: boolean) {
  const mock = vi.fn(async (path: string, init?: RequestInit) => {
    if (path === "/api/marketplace")
      return response({ simulated: true, items: [strategy] });
    if (path === "/api/marketplace/alpha-trend-btc") return response(detail);
    if (path === "/api/paper-portfolio/risk")
      return response({ simulated: true, snapshot_id: "book" });
    if (path.includes("/subscription-fit/"))
      return response({
        simulated: true,
        available: true,
        overlap_verdict: "Different",
        equal_risk_added_es: 75,
        equal_risk_combined_es: 175,
        after_bets: 1.98,
        before_bets: 1,
        strategy_count: 1,
        risk_note: "Standalone risk within baseline",
        suggested_capital: 7000,
        suggested_pct: 70,
        subscribe_capital: 7000,
        budget_pct: 25,
        windows: 178,
        recent_windows: 29,
        end: 1796947200,
      });
    if (path.endsWith("/marketplace-fit")) {
      const input = init?.body
        ? JSON.parse(String(init.body))
        : { allocated_capital: 10000 };
      const fit = {
        simulated: true,
        status: "estimated",
        snapshot_id: "book",
        es_before: 100,
        es_after: 220,
        delta_usd: 120,
        limit: 2500,
        contracts: 25,
        notional: 2500,
        allocated_capital: input.allocated_capital,
        unallocated: 50000,
        can_reserve: input.allocated_capital <= 50000,
      };
      return response(
        init?.method === "POST"
          ? fit
          : { simulated: true, items: { "alpha-trend-btc": fit } },
      );
    }
    if (path.endsWith("/subscriptions") && init?.method === "POST") {
      const input = JSON.parse(String(init.body)) as {
        allocated_capital: number;
      };
      return input.allocated_capital <= 50000
        ? response({
            simulated: true,
            allocated_capital: input.allocated_capital,
            status: "subscribed",
          })
        : response({ code: "insufficient_paper_capital" }, 409);
    }
    if (path.endsWith("/backtests") && init?.method === "POST") {
      if (reject) return response({ code: "incomplete_dataset" }, 422);
      return response({
        simulated: true,
        run_id: "persisted-run-id",
        counts: { equity: 2 },
        metrics,
        funding: "excluded",
        return_frequency: "5m",
        start: report.request.start,
        end: report.finalized_end,
      });
    }
    if (path.includes("/equity?"))
      return response({
        simulated: true,
        items: [
          { ts: 1781395500, equity: 10000 },
          { ts: 1796947200, equity: 9234.56 },
        ],
      });
    if (path.endsWith("/trades"))
      return response({
        simulated: true,
        items: [
          {
            entry_ts: 1781395500,
            exit_ts: 1781395800,
            contracts: 12,
            entry_price: 100,
            exit_price: 90,
            net_pnl: -120,
          },
        ],
        fills: [],
      });
    return response({ code: "unsupported" }, 404);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}
afterEach(() => vi.unstubAllGlobals());

it("loads a strategy and renders actual handed-back equity, metrics and trades", async () => {
  const fetch = network(false);
  mount();
  fireEvent.click(
    await screen.findByRole("button", { name: "View strategy AlphaTrend BTC" }),
  );
  await screen.findByRole("heading", { name: "AlphaTrend BTC" });
  expect(screen.getByText(/Delta Exchange India.*observed/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Run backtest" }));
  expect(await screen.findByText("$9,234.56")).toBeTruthy();
  expect(await screen.findByText("Equity points 2")).toBeTruthy();
  expect(await screen.findByText("-$120.00")).toBeTruthy();
  const run = fetch.mock.calls.find(([path]) => path.endsWith("/backtests"));
  expect(JSON.parse(String(run?.[1]?.body))).toMatchObject({
    dataset_id: report.id,
    config: { fast: 20, slow: 50, allocation: 0.25 },
  });
});

it("validates configuration and explains failed API runs without showing results", async () => {
  const fetch = network(true);
  mount();
  fireEvent.click(
    await screen.findByRole("button", { name: "View strategy AlphaTrend BTC" }),
  );
  const backtest = await screen.findByRole("group", {
    name: "Backtest parameters",
  });
  const fast = within(backtest).getByLabelText("Fast EMA periods");
  fireEvent.change(fast, { target: { value: "60" } });
  fireEvent.click(screen.getByRole("button", { name: "Run backtest" }));
  expect(screen.getByRole("alert").textContent).toMatch(/shorter/);
  expect(fetch.mock.calls.some(([path]) => path.endsWith("/backtests"))).toBe(
    false,
  );
  fireEvent.change(fast, { target: { value: "20" } });
  fireEvent.click(screen.getByRole("button", { name: "Run backtest" }));
  expect(await screen.findByText(/missing or invalid candles/)).toBeTruthy();
  expect(screen.queryByText("$9,234.56")).not.toBeTruthy();
});

it("subscribes using backend-reserved capital and reports insufficient capital", async () => {
  const fetch = network(false);
  mount();
  expect(await screen.findByText("Different")).toBeTruthy();
  expect(screen.getByText("Standalone risk within baseline")).toBeTruthy();
  fireEvent.click(
    await screen.findByRole("button", { name: "View strategy AlphaTrend BTC" }),
  );
  const capital = await screen.findByLabelText("Paper capital (USD)");
  await screen.findByText(/Risk-based maximum/);
  expect(screen.getByText("Different")).toBeTruthy();
  expect(
    screen.getByText(/Equal-risk combined loss.*Extra loss.*75/),
  ).toBeTruthy();
  expect((capital as HTMLInputElement).value).toBe("7000");
  expect(screen.queryByRole("button", { name: /^Subscribe$/ })).toBeNull();
  fireEvent.change(capital, { target: { value: "50001" } });
  fireEvent.click(
    screen.getByRole("button", { name: "Check fit with my book" }),
  );
  expect(
    await screen.findByText(/exceeds unallocated paper capital/),
  ).toBeTruthy();
  expect(
    (screen.getByRole("button", { name: /^Subscribe$/ }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  fireEvent.change(capital, { target: { value: "10000" } });
  fireEvent.click(
    screen.getByRole("button", { name: "Check fit with my book" }),
  );
  expect(await screen.findByText("$100.00 → $220.00")).toBeTruthy();
  fireEvent.change(capital, { target: { value: "9000" } });
  expect(screen.queryByRole("button", { name: /^Subscribe$/ })).toBeNull();
  fireEvent.click(
    screen.getByRole("button", { name: "Check fit with my book" }),
  );
  fireEvent.click(await screen.findByRole("button", { name: /^Subscribe$/ }));
  expect(await screen.findByText(/allocated. Open My Strategies/)).toBeTruthy();
  expect(fetch.mock.calls.some(([path]) => path.endsWith("/backtests"))).toBe(
    false,
  );
});
