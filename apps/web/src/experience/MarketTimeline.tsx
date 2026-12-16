import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { request } from "../api/client";
import { ActionError } from "../components/DeskUI";
import type { Page } from "./api";

type RecordedEvent = {
  checksum: string;
  label: string;
  observed: boolean;
  playable: boolean;
  start: number;
  end: number;
};
export type TimelineRange = {
  days?: number;
  start?: number;
  end?: number;
  event?: string;
  portfolio: boolean;
  fast: boolean;
};

export function openMarketClock(page: Page, key?: string, review = false) {
  const url = new URL(location.href);
  url.searchParams.set("market", key ? "replay" : "live");
  if (key) url.searchParams.set("rehearsal", key);
  else url.searchParams.delete("rehearsal");
  url.searchParams.set("workspace", page);
  url.searchParams.delete("view");
  if (review) url.searchParams.set("review", "reductions");
  else url.searchParams.delete("review");
  location.assign(url);
}

export function MarketTimeline({
  page,
  portfolio,
}: {
  page: Page;
  portfolio: boolean;
}) {
  const [open, show] = useState(false);
  const [range, select] = useState("30");
  const events = useQuery({
    queryKey: ["timeline", "recorded-events"],
    queryFn: () =>
      request<{ items: RecordedEvent[] }>("/experience/historical-library"),
    enabled: open && range === "event",
  });
  const start = useMutation({
    mutationFn: (body: TimelineRange) =>
      request<{ key: string }>("/timeline/start", body),
    onSuccess: ({ key }) => openMarketClock(page, key),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const button = (event.nativeEvent as SubmitEvent).submitter;
    const choice: TimelineRange = {
      portfolio,
      fast: button instanceof HTMLButtonElement && button.value === "fast",
    };
    if (range === "event") choice.event = String(form.get("event"));
    else if (range === "custom") {
      for (const field of ["start", "end"] as const) {
        choice[field] = Date.parse(String(form.get(field)) + "Z") / 1000;
      }
    } else choice.days = Number(range);
    start.mutate(choice);
  }

  return (
    <div className="timeline">
      <button aria-expanded={open} onClick={() => show(!open)}>
        {portfolio ? "Rehearse Portfolio" : "Rewind market"}
      </button>
      {open && (
        <form className="g-panel transport" onSubmit={submit}>
          <label>
            Historical window
            <select value={range} onChange={(e) => select(e.target.value)}>
              <option value="1">Last 24 hours</option>
              <option value="7">Last 7 days</option>
              <option value="12">Last 12 days</option>
              <option value="30">Last 30 days</option>
              <option value="custom">Custom UTC range</option>
              <option value="event">Recorded historical event</option>
            </select>
          </label>
          {range === "custom" && (
            <>
              <label>
                Start UTC{" "}
                <input type="datetime-local" name="start" step={300} required />
              </label>
              <label>
                End UTC{" "}
                <input type="datetime-local" name="end" step={300} required />
              </label>
            </>
          )}
          {range === "event" && (
            <label>
              Event
              <select name="event" required defaultValue="">
                <option value="" disabled>
                  Choose a verified event
                </option>
                {events.data?.items
                  .filter((event) => event.observed && event.playable)
                  .map((event) => (
                    <option key={event.checksum} value={event.checksum}>
                      {event.label} ·{" "}
                      {new Date(event.start * 1000).toISOString().slice(0, 10)}
                    </option>
                  ))}
              </select>
            </label>
          )}
          <button disabled={start.isPending}>Watch Replay</button>
          <button value="fast" disabled={start.isPending}>
            Fast Rehearsal
          </button>
          {start.isPending && (
            <span role="status">
              Checking and caching finalized Delta candles…
            </span>
          )}
          <ActionError error={start.error ?? events.error} />
        </form>
      )}
    </div>
  );
}
