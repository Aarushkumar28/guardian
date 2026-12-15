import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, request } from "./client";

afterEach(() => vi.unstubAllGlobals());
describe("frozen API client", () => {
  it("keeps a structured error without echoing request input", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            code: "kill_switch",
            message: "kill_switch",
            simulated: true,
          }),
          { status: 409 },
        ),
      ),
    );
    await expect(
      request("/interventions/id/approve", {}),
    ).rejects.toMatchObject({ code: "kill_switch", status: 409 });
  });
  it("refuses data without an explicit simulated label", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ es95: 123 }))),
    );
    await expect(request("/portfolio")).rejects.toBeInstanceOf(ApiError);
  });
  it("does not retry a mutation on failure", async () => {
    const fetcher = vi.fn().mockRejectedValue(new Error("offline"));
    vi.stubGlobal("fetch", fetcher);
    await expect(request("/kill", { reason: "stop" })).rejects.toThrow();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});

it("keeps a live browser session on its own portfolio routes", async () => {
  window.history.replaceState(null, "", "/?market=live");
  const fetcher = vi
    .fn()
    .mockImplementation(async () => Response.json({ simulated: true }));
  vi.stubGlobal("fetch", fetcher);
  try {
    for (const path of [
      "/paper-portfolio/orders",
      "/historical-paper/subscriptions",
      "/trading-bot",
      "/marketplace",
      "/intelligence/pair",
      "/backtests/id",
    ]) {
      await request(path);
      expect(fetcher.mock.lastCall?.[0]).toBe("/api/live" + path);
    }
    await request("/settings");
    expect(fetcher.mock.lastCall?.[0]).toBe("/api/settings");
  } finally {
    window.history.replaceState(null, "", "/");
  }
});
