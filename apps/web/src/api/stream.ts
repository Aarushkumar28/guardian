import type { StreamEvent, Tick } from "./types";
export interface StreamState {
  cursor: number | null;
  runId: string | null;
  history: Tick[];
}
export function initialStream(): StreamState {
  return { cursor: null, runId: null, history: [] };
}
export function reconnectUrl(base: string, cursor: number | null): string {
  const url = new URL(`${base}/stream`);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  if (cursor !== null) url.searchParams.set("after_seq", String(cursor));
  return url.toString();
}
export function reduceStream(
  state: StreamState,
  event: StreamEvent,
): StreamState {
  if (
    event.simulated !== true ||
    !Number.isSafeInteger(event.seq) ||
    event.type === "ping"
  )
    return state;
  if (
    event.type !== "hello" &&
    state.cursor !== null &&
    event.seq <= state.cursor
  )
    return state;
  // A reconnect hello may repeat the cursor. Its current state is not a missed tick.
  if (event.type === "hello")
    return {
      ...state,
      runId:
        typeof event.payload.run_id === "string"
          ? event.payload.run_id
          : state.runId,
      history:
        typeof event.payload.run_id === "string" &&
        event.payload.run_id !== state.runId
          ? []
          : state.history,
      cursor:
        state.cursor === null ? event.seq : Math.max(state.cursor, event.seq),
    };
  if (event.type !== "tick") return { ...state, cursor: event.seq };
  const t = event.payload;
  if (
    typeof t.run_id !== "string" ||
    typeof t.tick_index !== "number" ||
    typeof t.es95 !== "number" ||
    !Number.isFinite(t.es95) ||
    !["green", "amber", "red"].includes(String(t.ladder_level))
  )
    return { ...state, cursor: event.seq };
  const tick = t as unknown as Tick;
  const history =
    state.runId === tick.run_id
      ? state.history.filter((p) => p.tick_index !== tick.tick_index)
      : [];
  return {
    cursor: event.seq,
    runId: tick.run_id,
    history: [...history, tick].sort((a, b) => a.tick_index - b.tick_index),
  };
}
