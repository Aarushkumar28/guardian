import { request } from "./client";
import type { PaperSession } from "./paper";

export type DemoConfig = {
  currency: "INR" | "USD";
  rate: number;
  rate_date: string;
  source: string;
  latest: number | null;
  market_experience?: boolean;
  live_market_default?: boolean;
  live_workspace?: boolean;
  auto_enabled: boolean;
  webhook_enabled: boolean;
};

type Advice = {
  snapshot_id: string;
  before: number;
  after: number;
  reason: string;
};

type Result = Advice & { status: "executed" | "rejected" };

export const demoApi = {
  config: () => request<DemoConfig>("/paper-demo/config", undefined, "GET"),
  advice: () =>
    request<{
      suggestion: Advice | null;
      history: { id: number; ts: string; type: string; payload: Advice }[];
    }>("/paper-demo/advice", undefined, "GET"),
  open: () => request<PaperSession>("/paper-demo/open", undefined, "POST"),
  step: (auto_paper_cut: boolean) =>
    request<{
      session: PaperSession;
      suggestion: Advice | null;
      result: Result | null;
    }>("/paper-demo/step", { auto_paper_cut }),
  decide: (snapshot_id: string, action: "approve" | "reject") =>
    request<Result>("/paper-demo/decision", { snapshot_id, action }),
};

export function displayMoney(value: number, config?: DemoConfig): string {
  const inr = config?.currency === "INR";
  return new Intl.NumberFormat(inr ? "en-IN" : "en-US", {
    style: "currency",
    currency: inr ? "INR" : "USD",
    maximumFractionDigits: inr ? 0 : 2,
  }).format(inr ? value * config.rate : value);
}
