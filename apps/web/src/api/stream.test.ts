import type { StreamEvent } from "./types";
import { describe, expect, it } from "vitest";
import { initialStream, reduceStream, reconnectUrl } from "./stream";

describe("persisted stream cursor", () => {
  it("deduplicates data, ignores ping and records actual ticks only", () => {
    const hello: StreamEvent = {
      seq: 9,
      type: "hello",
      ts: "now",
      simulated: true,
      payload: {
        run_id: "run",
        tick_index: 3,
        es95: 100,
        ladder_level: "green",
      },
    };
    let state = reduceStream(initialStream(), hello);
    state = reduceStream(state, { ...hello, seq: 10, type: "tick" });
    state = reduceStream(state, { ...hello, seq: 10, type: "tick" });
    state = reduceStream(state, { ...hello, seq: 10, type: "ping" });
    expect(state.cursor).toBe(10);
    expect(state.history).toHaveLength(1);
    expect(reconnectUrl("http://localhost/api", state.cursor)).toBe(
      "ws://localhost/api/stream?after_seq=10",
    );
  });
  it("clears history across runs and accepts a lower seek tick with a newer sequence", () => {
    let s = reduceStream(initialStream(), {
      seq: 1,
      type: "tick",
      simulated: true,
      ts: "a",
      payload: { run_id: "a", tick_index: 5, es95: 50, ladder_level: "red" },
    });
    s = reduceStream(s, {
      seq: 2,
      type: "tick",
      simulated: true,
      ts: "b",
      payload: { run_id: "a", tick_index: 2, es95: 20, ladder_level: "green" },
    });
    expect(s.history.map((t) => t.tick_index)).toEqual([2, 5]);
    s = reduceStream(s, {
      seq: 3,
      type: "tick",
      simulated: true,
      ts: "c",
      payload: { run_id: "b", tick_index: 0, es95: 10, ladder_level: "green" },
    });
    expect(s.history).toHaveLength(1);
  });
});

it("does not accept non-finite ticks or an unlabelled event", () => {
  const initial = initialStream();
  const event = {
    simulated: true as const,
    type: "tick",
    seq: 1,
    ts: "now",
    payload: {
      run_id: "a",
      tick_index: 1,
      es95: Infinity,
      ladder_level: "red",
    },
  };
  expect(reduceStream(initial, event).history).toEqual([]);
  expect(reduceStream(initial, { ...event, simulated: false as never })).toBe(
    initial,
  );
});

it("drops local tick history when reconnect hello names a new run", () => {
  const initial = reduceStream(initialStream(), {
    simulated: true,
    seq: 10,
    type: "tick",
    ts: "now",
    payload: { run_id: "old", tick_index: 1, es95: 20, ladder_level: "red" },
  });
  const state = reduceStream(initial, {
    simulated: true,
    seq: 10,
    type: "hello",
    ts: "later",
    payload: { run_id: "new" },
  });
  expect(state.runId).toBe("new");
  expect(state.history).toEqual([]);
});
