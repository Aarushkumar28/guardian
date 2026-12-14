import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { initialStream, reconnectUrl, reduceStream } from "./stream";
import type { StreamEvent } from "./types";
import { INVALIDATE_MS, POLL_MS, RECONNECT_MS } from "../constants";

export function useRead<T>(
  key: unknown[],
  load: (signal?: AbortSignal) => Promise<T>,
  enabled = true,
) {
  return useQuery({
    queryKey: key,
    queryFn: ({ signal }) => load(signal),
    enabled,
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: Infinity,
  });
}
export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => api.health(signal),
    retry: false,
    refetchInterval: (q) => (q.state.data?.warm ? false : POLL_MS),
    refetchOnWindowFocus: false,
  });
}
export function useAction() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (action: () => Promise<unknown>) => action(),
    retry: false,
    onSuccess: () => client.invalidateQueries({ queryKey: ["desk"] }),
  });
}
export function useStream(enabled: boolean) {
  const [state, setState] = useState(initialStream);
  const [status, setStatus] = useState("Connecting");
  const [stale, setStale] = useState(true);
  const [lastUpdate, setLastUpdate] = useState<string | null>(null);
  const [lastReceivedAt, setLastReceivedAt] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const cursor = useRef<number | null>(null);
  const client = useQueryClient();
  useEffect(() => {
    if (!enabled) return;
    let socket: WebSocket | undefined;
    let reconnect: ReturnType<typeof setTimeout> | undefined;
    let invalidate: ReturnType<typeof setTimeout> | undefined;
    let disposed = false;
    let epoch = 0;
    let latestTimestamp: string | null = null;
    function connect() {
      if (disposed) return;
      socket = new WebSocket(
        reconnectUrl(
          new URL("/api", window.location.href).toString(),
          cursor.current,
        ),
      );
      socket.onopen = () => {
        setStatus("Connected");
        setStale(true);
        void client.invalidateQueries({ queryKey: ["desk"] });
      };
      socket.onmessage = (message) => {
        let event: StreamEvent;
        try {
          event = JSON.parse(String(message.data));
        } catch {
          return;
        }
        if (
          !event ||
          event.simulated !== true ||
          !Number.isSafeInteger(event.seq) ||
          event.type === "ping"
        )
          return;
        const previous = cursor.current;
        if (
          event.type !== "hello" &&
          previous !== null &&
          event.seq <= previous
        )
          return;
        setState((old) => reduceStream(old, event));
        cursor.current =
          previous === null ? event.seq : Math.max(previous, event.seq);
        latestTimestamp = typeof event.ts === "string" ? event.ts : null;
        if (!invalidate) {
          const scheduledEpoch = epoch;
          invalidate = setTimeout(() => {
            invalidate = undefined;
            const timestamp = latestTimestamp;
            void client.invalidateQueries({ queryKey: ["desk"] }).then(() => {
              if (!disposed && epoch === scheduledEpoch) {
                setLastUpdate(timestamp);
                setLastReceivedAt(new Date().toISOString());
                setStale(false);
              }
            });
          }, INVALIDATE_MS);
        }
      };
      socket.onclose = (event) => {
        if (disposed) return;
        epoch += 1;
        clearTimeout(invalidate);
        invalidate = undefined;
        setStale(true);
        // A fresh server's event log may be shorter than the saved session cursor.
        if (event.code === 1008 || event.code === 1013) {
          cursor.current = null;
          setState(initialStream());
          setNotice(
            "Missed history is unavailable. Reconnecting from the latest event; the chart starts again.",
          );
        }
        setStatus("Reconnecting");
        reconnect = setTimeout(connect, RECONNECT_MS);
      };
      socket.onerror = () => socket?.close();
    }
    connect();
    return () => {
      disposed = true;
      clearTimeout(reconnect);
      clearTimeout(invalidate);
      socket?.close();
    };
  }, [enabled, client]);
  return { state, status, notice, stale, lastUpdate, lastReceivedAt };
}
