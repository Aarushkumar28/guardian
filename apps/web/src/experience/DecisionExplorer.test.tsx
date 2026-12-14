import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DeltaDemoStatus } from "./ConnectedDemo";

afterEach(() => vi.unstubAllGlobals());

it("shows the public testnet gate without requiring a simulation label", async () => {
  const fetchStatus = vi.fn().mockResolvedValue(
    Response.json({
      state: "disabled",
      read_endpoints: [],
      checked_at: null,
    }),
  );
  vi.stubGlobal("fetch", fetchStatus);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <DeltaDemoStatus />
    </QueryClientProvider>,
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Verify testnet access" }),
  );
  expect(
    await screen.findByText("Testnet reads are disabled on this server."),
  ).toBeTruthy();
  expect(fetchStatus).toHaveBeenCalledWith("/api/delta-demo/connection", {
    cache: "no-store",
  });
});
