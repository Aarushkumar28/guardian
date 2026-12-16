import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { GuardianBook } from "./GuardianBook";

vi.mock("../components/ComparisonChart", () => ({
  ComparisonChart: () => null,
}));

afterEach(() => vi.unstubAllGlobals());

it("reports gross and net from the same positions without animating one amount", async () => {
  vi.stubGlobal("localStorage", { getItem: () => null });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({
        simulated: true,
        snapshot_id: "snapshot",
        market_as_of: 1796515200,
        account: {
          equity: 50000,
          positions: [
            {
              instrument: "BTCUSD",
              strategy_instance_id: "a",
              name: "A",
              notional: 1877.06,
            },
            {
              instrument: "ETHUSD",
              strategy_instance_id: "b",
              name: "B",
              notional: -14.23,
            },
          ],
        },
        budget: 3000,
        report: null,
        instances: [],
        names: {},
        events: [],
        curve: [],
        down_shocks: {},
        horizon_days: 2,
      }),
    ),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <GuardianBook locked={false} />
    </QueryClientProvider>,
  );
  const heading = await screen.findByRole("heading", {
    name: "Market exposure",
  });
  const exposure = within(heading.parentElement!);
  expect(exposure.getByText("$1,891.29")).toBeTruthy();
  expect(exposure.getByText("$1,862.83")).toBeTruthy();
});
