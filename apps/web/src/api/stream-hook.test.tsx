import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useStream } from "./hooks";
it("reconnects with the last cursor, cleans listeners and does not replay duplicate ticks", () => {
  vi.useFakeTimers();
  const sockets: MockSocket[] = [];
  class MockSocket {
    onopen: (() => void) | null = null;
    onclose: ((event: { code: number }) => void) | null = null;
    onmessage: ((event: { data: string }) => void) | null = null;
    onerror: (() => void) | null = null;
    constructor(public url: string) {
      sockets.push(this);
    }
    close() {}
  }
  vi.stubGlobal("WebSocket", MockSocket);
  const client = new QueryClient();
  const wrapper = ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const { result, unmount } = renderHook(() => useStream(true), { wrapper });
  const event = {
    simulated: true,
    seq: 4,
    type: "tick",
    ts: "now",
    payload: { run_id: "a", tick_index: 1, es95: 22, ladder_level: "green" },
  };
  act(() => {
    sockets[0].onopen?.();
    sockets[0].onmessage?.({ data: JSON.stringify(event) });
    sockets[0].onclose?.({ code: 1006 });
    vi.advanceTimersByTime(1000);
  });
  expect(sockets[1].url).toContain("after_seq=4");
  act(() => {
    sockets[1].onmessage?.({ data: JSON.stringify(event) });
  });
  expect(result.current.state.history).toHaveLength(1);
  unmount();
  vi.runOnlyPendingTimers();
  expect(sockets).toHaveLength(2);
  vi.useRealTimers();
});

it.each([1008, 1013])(
  "resets the reducer cursor when the server refuses resume (%s)",
  (code) => {
    vi.useFakeTimers();
    const sockets: MockSocket[] = [];
    class MockSocket {
      onopen: (() => void) | null = null;
      onclose: ((event: { code: number }) => void) | null = null;
      onmessage: ((event: { data: string }) => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(public url: string) {
        sockets.push(this);
      }
      close() {}
    }
    vi.stubGlobal("WebSocket", MockSocket);
    const client = new QueryClient();
    const wrapper = ({ children }: { children: React.ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result, unmount } = renderHook(() => useStream(true), { wrapper });
    const tick = (seq: number) => ({
      simulated: true,
      seq,
      type: "tick",
      ts: "now",
      payload: {
        run_id: "new",
        tick_index: seq,
        es95: 22,
        ladder_level: "green",
      },
    });
    act(() => {
      sockets[0].onmessage?.({ data: JSON.stringify(tick(400)) });
      sockets[0].onclose?.({ code });
      vi.advanceTimersByTime(1000);
    });
    act(() => sockets[1].onmessage?.({ data: JSON.stringify(tick(2)) }));
    expect(result.current.state.cursor).toBe(2);
    expect(result.current.state.history).toHaveLength(1);
    unmount();
    vi.useRealTimers();
  },
);

it("marks disconnected figures stale and clears only after resumed data refresh", async () => {
  vi.useFakeTimers();
  const sockets: MockSocket[] = [];
  class MockSocket {
    onopen: (() => void) | null = null;
    onclose: ((e: { code: number }) => void) | null = null;
    onmessage: ((e: { data: string }) => void) | null = null;
    onerror: (() => void) | null = null;
    constructor(public url: string) {
      sockets.push(this);
    }
    close() {}
  }
  vi.stubGlobal("WebSocket", MockSocket);
  const client = new QueryClient();
  const wrapper = ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const { result, unmount } = renderHook(() => useStream(true), { wrapper });
  expect(result.current.stale).toBe(true);
  await act(async () => {
    sockets[0].onopen?.();
    sockets[0].onmessage?.({
      data: JSON.stringify({
        simulated: true,
        seq: 1,
        type: "hello",
        ts: "2026-01-05T06:00:00+00:00",
        payload: { run_id: "a" },
      }),
    });
    await vi.advanceTimersByTimeAsync(250);
  });
  expect(result.current.stale).toBe(false);
  expect(result.current.lastUpdate).toBe("2026-01-05T06:00:00+00:00");
  expect(result.current.lastReceivedAt).toBe(new Date().toISOString());
  expect(result.current.lastReceivedAt).not.toBe(result.current.lastUpdate);
  act(() => sockets[0].onclose?.({ code: 1006 }));
  expect(result.current.stale).toBe(true);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1000);
    sockets[1].onopen?.();
  });
  expect(result.current.stale).toBe(true);
  await act(async () => {
    sockets[1].onmessage?.({
      data: JSON.stringify({
        simulated: true,
        seq: 1,
        type: "hello",
        ts: "2026-01-05T12:00:00+00:00",
        payload: { run_id: "b" },
      }),
    });
    await vi.advanceTimersByTimeAsync(250);
  });
  expect(result.current.stale).toBe(false);
  expect(result.current.state.runId).toBe("b");
  unmount();
  vi.useRealTimers();
});
