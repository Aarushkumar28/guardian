import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import App from "./App";
import { api } from "./api/client";
import { fixtures } from "./test/fixtures";
import { paperApi } from "./api/paper";
import { demoApi } from "./api/demo";


it("opens the risk desk with the three workflow screens, exposes paper provenance and keeps the kill switch reachable", async () => {
  vi.spyOn(demoApi, "config").mockResolvedValue({currency:"USD", rate:1, rate_date:"", source:"", latest:null, auto_enabled:false, webhook_enabled:false, live_workspace:false});
  vi.spyOn(api, "settings").mockResolvedValue(fixtures().settings);
  vi.spyOn(paperApi, "risk").mockRejectedValue(new Error("Offline"));
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <App />
    </QueryClientProvider>,
  );
  expect(screen.queryByRole("heading", { name: "My Algorithms" })).toBeNull();
  expect(await screen.findByRole("heading", { name: "My Algorithms" })).toBeTruthy();
  const nav = within(screen.getByRole("navigation", { name: "Primary" }));
  expect(
    nav.getAllByRole("button").map((button) => button.textContent),
  ).toEqual(["My Algorithms", "Add & Check", "Guardian Report"]);
  fireEvent.click(screen.getByText("Paper", { exact: true }));
  expect(screen.getByText(/no real orders/i)).toBeTruthy();
  fireEvent.click(
    await screen.findByRole("button", { name: /Kill switch: off/i }),
  );
  expect(
    await screen.findByRole("heading", { name: "Account kill switch" }),
  ).toBeTruthy();
  expect(api.settings).toHaveBeenCalled();
});

it("opens the live workspace on the synchronized market dashboard", async () => {
  vi.spyOn(api, "settings").mockResolvedValue(fixtures().settings);
  vi.spyOn(paperApi, "risk").mockRejectedValue(new Error("Waiting for market"));
  vi.spyOn(demoApi, "config").mockResolvedValue({
    currency: "USD",
    rate: 1,
    rate_date: "",
    source: "",
    latest: null,
    auto_enabled: false,
    webhook_enabled: false,
    live_workspace: true,
  });
  vi.spyOn(paperApi, "liveMarket").mockResolvedValue({
    enabled: true,
    state: "idle",
    session_id: null,
    missing_candle_open: null,
    as_of: null,
    prices: {},
    series: { BTCUSD: [], ETHUSD: [], SOLUSD: [], XRPUSD: [] },
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <App />
    </QueryClientProvider>,
  );
  expect(await screen.findByRole("heading", { name: "Live Market" })).toBeTruthy();
  expect(await screen.findByRole("button", { name: /SOLUSD.*waiting/i })).toBeTruthy();
  expect(screen.getByRole("button", { name: /XRPUSD.*waiting/i })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Connect live paper market" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Open recorded demo" })).toBeNull();
});
