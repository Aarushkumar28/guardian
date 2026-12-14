import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PaperTrade } from "./screens/PaperTrade";

afterEach(() => vi.unstubAllGlobals());

it("pins a manual fill to its check and refreshes Guardian from the same paper portfolio", async () => {
  let filled = false;
  const token = "first-revision";
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    const receipt = {
      id: "fill",
      ts: 1781395500,
      symbol: "ETHUSD",
      side: "buy",
      contracts: 1,
      fill_price: 20,
      after_trade_es95: 10,
    };
    let body: Record<string, unknown>;
    if (path.endsWith("/risk")) {
      body = {
        snapshot_id: filled ? "updated-revision" : token,
        fill_count: filled ? 1 : 0,
        account: { positions: [] },
        market_as_of: 1781395500,
        quote_status: null,
        quotes: { ETHUSD: 20 },
        report: { es95: filled ? 10 : 0, ci_low: 0, ci_high: 15 },
        ladder_level: "green",
        budget: 2500,
        horizon_days: 2,
      };
    } else if (path.endsWith("/preflight")) {
      body = {
        snapshot_id: token,
        es_before: 0,
        es_after: 10,
        delta_usd: 10,
        delta_pct: null,
        needs_override: false,
        fill_price: 20,
        fee: 0.0323,
      };
    } else if (init?.method === "POST") {
      expect(JSON.parse(String(init.body))).toMatchObject({
        snapshot_id: token,
        symbol: "ETHUSD",
        contracts: 1,
        confirm_override: false,
      });
      filled = true;
      body = receipt;
    } else {
      body = { items: filled ? [receipt] : [] };
    }
    return new Response(JSON.stringify({ simulated: true, ...body }));
  });
  vi.stubGlobal("fetch", fetch);
  const queries = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queries}>
      <PaperTrade
        initialSymbol="ETHUSD"
        kill={false}
        openStrategies={vi.fn()}
      />
    </QueryClientProvider>,
  );
  await screen.findByText(/Last finalized close/);
  fireEvent.click(screen.getByRole("button", { name: "Check portfolio risk" }));
  expect(await screen.findByText(/Fee \$0\.0323/)).toBeTruthy();
  fireEvent.click(
    await screen.findByRole("button", { name: "Place paper order" }),
  );
  expect(await screen.findByText(/1 recorded paper fills/)).toBeTruthy();
  expect(await screen.findByText(/buy 1 ETHUSD/)).toBeTruthy();
});
