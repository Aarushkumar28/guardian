import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { HistoricalMarketLibrary } from "./MarketProviders";

vi.mock("../components/ComparisonChart", () => ({
  ComparisonChart: ({ label }: { label: string }) => (
    <div role="img" aria-label={label} />
  ),
}));
vi.mock("../api/client", async (original) => ({
  ...(await original<typeof import("../api/client")>()),
  request: vi.fn().mockResolvedValue({ items: [] }),
}));

it("keeps replay configuration across workspaces and hides future comparisons during blind replay", () => {
  const client = new QueryClient();
  client.setQueryData(["experience", "historical-library", "synthetic"], {
    items: [
      {
        playable: true,
        observed: false,
        checksum: "test",
        category: "uptrend",
        label: "Synthetic rise",
        source: "synthetic",
        start: 100,
        end: 400,
        prices: [],
        change: 0,
        volatility_per_bar: 0,
        max_drawdown: 0,
        observations: 2,
      },
    ],
  });
  render(
    <QueryClientProvider client={client}>
      <HistoricalMarketLibrary synthetic />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Open scenario" }));
  const capital = screen.getByRole("spinbutton", {
    name: /Starting paper capital/,
  });
  fireEvent.change(capital, { target: { value: "12000" } });
  const nav = within(
    screen.getByRole("navigation", { name: "Scenario workspace" }),
  );
  fireEvent.click(nav.getByRole("button", { name: "Compare Results" }));
  expect(screen.getByText(/unlock after blind playback ends/)).toBeTruthy();
  expect(
    screen.queryByRole("img", { name: "Scenario market closes" }),
  ).toBeNull();
  fireEvent.click(nav.getByRole("button", { name: "Replay" }));
  expect((screen.getByRole("spinbutton") as HTMLInputElement).value).toBe(
    "12000",
  );
  fireEvent.click(screen.getByRole("button", { name: "Market exploration" }));
  expect(
    screen.getByRole("img", { name: "Scenario market closes" }),
  ).toBeTruthy();
});
