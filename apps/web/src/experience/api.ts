import { useQuery } from "@tanstack/react-query";
import { request } from "../api/client";
import type { PaperAccount, PaperInstance, PaperRisk } from "../api/paper";
import type { BacktestConfig, BookFit } from "../api/marketplace";

export type Page =
  "Markets" | "Marketplace" | "Build a bot" | "My strategies" | "Guardian";
export type Bar = {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
};
export type Asset = {
  price: number;
  change: number;
  candles: Bar[];
  spark: number[];
};
type Frame = {
  as_of: number;
  state: string;
  speed: number;
  observed: boolean;
  assets: Record<string, Asset>;
  account: PaperAccount;
  instances: PaperInstance[];
  activity: {
    id: string;
    name: string;
    symbol: string;
    price: number;
    side: string;
    ts: number;
  }[];
};
export type Listing = {
  id: string;
  name: string;
  category: string;
  symbol: string;
  description: string;
  defaults: BacktestConfig;
  spark: { equity: number }[];
  return: number;
};
export type ReductionKind = "trim" | "close";
export type Cut = {
  kind: ReductionKind;
  snapshot_id: string;
  before: number;
  after: number;
  cuts: Record<string, number>;
  gross_before: number;
  gross_after: number;
  estimated_cost: number;
};
export const experience = {
  frame: (signal?: AbortSignal) =>
    request<Frame>("/experience/market", undefined, "GET", signal),
  control: (action: "play" | "pause" | "speed", speed?: number) =>
    request("/experience/control", { action, speed }),
  catalog: () => request<{ items: Listing[] }>("/experience/catalog"),
  guardian: () => request<GuardianSnapshot>("/experience/guardian"),
  history: () =>
    request<GuardianSnapshot>("/experience/guardian?full_history=true"),
  relationships: (
    method = "pearson",
    window = 30,
    left?: string,
    right?: string,
  ) =>
    request<Relationships>(
      "/experience/relationships?" +
        new URLSearchParams({
          method,
          window: String(window),
          ...(left && right ? { left, right } : {}),
        }),
    ),
  shock: (symbol: string, move: number, cut?: Cut) =>
    request<{
      pnl: number;
      rows: Record<string, number>;
      budget: number;
      exposure: number;
      remaining_equity: number;
      mark: number | null;
      mitigated_pnl: number | null;
    }>(
      "/experience/shock?" +
        new URLSearchParams({
          symbol,
          move: String(move),
          ...(cut ? { kind: cut.kind, revision: cut.snapshot_id } : {}),
        }),
    ),
  shockPresets: () =>
    request<{ presets: Record<string, [number, number]> }>(
      "/experience/shock-presets",
    ),
  fit: (body: {
    strategy_id: string;
    version?: string;
    capital: number;
    config: Record<string, number>;
  }) =>
    request<
      BookFit & {
        composition?: {
          current: Record<string, number>;
          proposed: Record<string, number>;
        };
        hourly_volatility?: {
          before: number | null;
          after: number | null;
          count: number;
        };
        historical_relationships?: {
          name: string;
          value: number | null;
          count: number;
        }[];
      }
    >("/experience/fit", body),
  activate: (body: {
    strategy_id: string;
    version?: string;
    capital: number;
    config: Record<string, number>;
    request_id: string;
    snapshot_id: string;
  }) => request<PaperInstance>("/experience/activate", body),
  historicalStress: (day: number) =>
    request<{ rows: Record<string, number | null> }>(
      `/experience/historical-stress?day=${day}`,
    ),
  cutOptions: () =>
    request<{ snapshot_id: string; as_of: number | null; options: Cut[] }>(
      "/experience/reduction/options",
    ),
  previewCut: (kind: ReductionKind) =>
    request<{ suggestion: Cut | null }>(
      `/experience/reduction/preview?kind=${kind}`,
      {},
    ),
  approveCut: (snapshot_id: string, kind: ReductionKind) =>
    request<{ fills: unknown[]; actual_es: number; actual_gross: number }>(
      "/experience/reduction/approve",
      {
        snapshot_id,
        kind,
      },
    ),
};
export function useFrame() {
  return useQuery({
    queryKey: ["experience", "frame"],
    queryFn: ({ signal }) => experience.frame(signal),
    refetchInterval: 650,
    staleTime: 350,
  });
}
export const cash = (n: number) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: n < 1 && n > 0 ? 4 : 2,
    maximumFractionDigits: n < 1 && n > 0 ? 4 : 2,
  }).format(n);
export const pct = (n: number) =>
  new Intl.NumberFormat("en-US", {
    style: "percent",
    maximumFractionDigits: 1,
  }).format(n);
export const clock = (ts: number) =>
  new Date(ts * 1000).toISOString().slice(11, 16);
export const assetName = (symbol: string) => symbol.replace(/USD$/, "");

export type GuardianSnapshot = PaperRisk & {
  down_shocks: Record<string, number>;
  instances: PaperInstance[];
  names: Record<string, string>;
  curve: { ts: number; equity: number; drawdown: number }[];
  events: { ts: number; id: string; strategy: string; description: string }[];
};
export type Relationship = {
  left: string;
  right: string;
  value: number | null;
  count: number;
  reason: string | null;
  equity?: { ts: number; left: number; right: number }[];
  rolling?: [number, number | null][];
};
export type Relationships = {
  pairs: Relationship[];
  start: number;
  end: number;
  method: string;
  window: number;
};
